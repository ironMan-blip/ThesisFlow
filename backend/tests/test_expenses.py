import csv
import io
from datetime import datetime, timedelta
from pathlib import Path

from app import virus_scan
from app.config import settings
from app.models.expense import MAX_AMOUNT, MAX_CAP, MAX_RECEIPT_MB
from app.models.thesis import Thesis, ThesisStatus
from app.models.user import Role
from app.schemas.milestone import DHAKA
from tests.helpers import PDF, ask_supervisor, auth, make_pdf, me

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40
PDF_FILE = ("r.pdf", PDF, "application/pdf")


def today():
    return datetime.now(DHAKA).date()


def group(client, db, n=0, co=False, register=True):
    """A thesis group, registered for P1 unless told not to. Returns (student, supervisor, co-supervisor or None, thesis id)."""
    s = auth(client, db, f"s{n}@x.com")
    sup = auth(client, db, f"sup{n}@x.com", Role.faculty)
    res = ask_supervisor(client, db, s, sup)
    assert res.status_code == 201, res.json()
    tid = res.json()["thesis"]["id"]
    assert client.post(f"/api/theses/requests/{tid}/accept", headers=sup).status_code == 204
    co_h = auth(client, db, f"co{n}@x.com", Role.faculty) if co else None
    if co:
        assert client.post("/api/theses/mine/co-supervisor", headers=s, json={"co_supervisor_id": me(client, co_h)["id"]}).status_code == 200
        for h in (co_h, sup):
            assert client.post(f"/api/theses/requests/{tid}/accept", headers=h).status_code == 204
    if register:
        assert client.post("/api/theses/mine/register", headers=s).status_code == 200
    return s, sup, co_h, tid


def fields(amount=100, **over):
    return {"category": "printing", "description": "Poster", "amount": amount, "spent_on": today().isoformat(), **over}


def add(client, h, amount=100, receipt=None, **over):
    return client.post("/api/expenses/mine", headers=h, data=fields(amount, **over), files={"receipt": receipt} if receipt else None)


def mine(client, h):
    return client.get("/api/expenses/mine", headers=h).json()


def listing(client, h, tid):
    return client.get(f"/api/expenses/thesis/{tid}", headers=h)


def decide(client, h, eid, action="approve", **body):
    return client.post(f"/api/expenses/{eid}/{action}", headers=h, json=body or None)


def receipts_on_disk():
    folder = Path(settings.upload_dir) / "receipts"
    return len(list(folder.glob("*"))) if folder.exists() else 0


def test_student_logs_an_expense_and_the_right_people_see_it(client, db):
    s, sup, _, tid = group(client, db)
    res = add(client, s, 150, category="gpu_cloud", description="  20 GPU hours ")
    assert res.status_code == 201, res.json()
    data = res.json()
    e = data["expenses"][0]
    assert (data["thesis"]["id"], data["can_add"], data["block"]) == (tid, True, None)
    assert (e["amount"], e["description"], e["category_label"], e["status"], e["has_receipt"]) == (150, "20 GPU hours", "GPU or cloud time", "pending", False)
    assert (e["can_edit"], e["can_delete"], e["can_decide"]) == (True, True, False)
    assert e["submitted_by"]["id"] == me(client, s)["id"]

    seen = listing(client, sup, tid).json()
    assert [x["id"] for x in seen["expenses"]] == [e["id"]]
    assert (seen["can_add"], seen["expenses"][0]["can_edit"], seen["expenses"][0]["can_decide"]) == (False, False, True)

    coord = auth(client, db, "c@x.com", Role.coordinator)
    assert listing(client, coord, tid).status_code == 404  # coordinators never see theses
    assert client.get("/api/expenses/mine", headers=coord).status_code == 403
    assert client.get("/api/expenses/mine", headers=sup).status_code == 403
    assert add(client, sup).status_code == 403 and add(client, coord).status_code == 403
    assert listing(client, auth(client, db, "o@x.com", Role.faculty), tid).status_code == 404
    other = auth(client, db, "other@x.com")
    assert listing(client, other, tid).status_code == 404
    state = mine(client, other)
    assert (state["thesis"], state["expenses"], state["can_add"]) == (None, [], False) and "Form a thesis group" in state["block"]


def test_validation(client, db):
    s, _, _, _ = group(client, db)
    status = lambda **over: add(client, s, **over).status_code
    assert (status(amount=0), status(amount=-5), status(amount=MAX_AMOUNT + 1)) == (422, 422, 422)
    assert status(category="food") == 422
    assert (status(description="   "), status(description="x" * 201)) == (422, 422)
    assert status(spent_on=(today() + timedelta(days=1)).isoformat()) == 422
    assert (status(spent_on="1999-12-31"), status(spent_on="not a date")) == (422, 422)
    assert client.post("/api/expenses/mine", headers=s, data={"category": "printing"}).status_code == 422
    assert (status(amount=MAX_AMOUNT), status(spent_on=today().isoformat())) == (201, 201)  # the edges are fine


def test_a_receipt_named_with_a_leading_dot_gets_a_plain_name(client, db):
    s = group(client, db)[0]
    res = add(client, s, 1, receipt=(".pdf", PDF, "application/pdf"))
    assert res.json()["expenses"][0]["receipt_name"] == "receipt.pdf"  # ".pdf" would save as a hidden file


def test_receipts_are_checked_scanned_and_only_the_right_people_open_them(client, db, monkeypatch):
    s, sup, _, tid = group(client, db)
    res = add(client, s, 100, receipt=("..\\evil/inv.pdf", PDF, "application/pdf"))
    assert res.status_code == 201, res.json()
    e = res.json()["expenses"][0]
    assert (e["has_receipt"], e["receipt_name"]) == (True, "inv.pdf")  # no folder part
    got = lambda h, eid=e["id"]: client.get(f"/api/expenses/{eid}/receipt", headers=h)
    r = got(s)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content[:5] == b"%PDF-"
    assert "attachment" in r.headers["content-disposition"]
    assert got(sup).status_code == 200
    png = add(client, s, 50, receipt=("shot.png", PNG, "image/png")).json()["expenses"][0]["id"]
    assert got(s, png).headers["content-type"] == "image/png"
    assert receipts_on_disk() == 2

    coord = auth(client, db, "c@x.com", Role.coordinator)
    for h in (coord, auth(client, db, "o@x.com", Role.faculty), auth(client, db, "other@x.com")):
        assert got(h).status_code == 404
    no_receipt = add(client, s, 10).json()["expenses"][0]["id"]
    assert got(s, no_receipt).status_code == 404

    attached = make_pdf(lambda w: w.add_attachment("run.exe", b"MZ"))
    big = b"%PDF-" + b"0" * (MAX_RECEIPT_MB * 1024 * 1024)
    assert add(client, s, receipt=("r.txt", b"hello", "text/plain")).status_code == 422
    assert add(client, s, receipt=("r.pdf", b"", "application/pdf")).status_code == 422
    assert add(client, s, receipt=("r.pdf", attached, "application/pdf")).status_code == 422  # an attached program
    assert add(client, s, receipt=("r.pdf", big, "application/pdf")).status_code == 413
    monkeypatch.setattr(virus_scan, "scan", lambda path: "Eicar-Test-Signature")
    assert add(client, s, receipt=PDF_FILE).status_code == 422  # malware

    def down(path):
        raise virus_scan.ScannerUnavailable("down")

    monkeypatch.setattr(virus_scan, "scan", down)
    assert add(client, s, receipt=PDF_FILE).status_code == 503  # fails closed
    assert receipts_on_disk() == 2  # the refused files left nothing behind
    assert len(mine(client, s)["expenses"]) == 3


def test_expenses_need_a_registered_thesis_and_are_read_only_once_it_ends(client, db):
    s = auth(client, db, "s@x.com")
    assert add(client, s).status_code == 409  # no thesis group
    sup = auth(client, db, "sup@x.com", Role.faculty)
    ask_supervisor(client, db, s, sup)
    assert add(client, s).status_code == 409 and "not accepted" in mine(client, s)["block"]

    s2, _, _, _ = group(client, db, n=2, register=False)
    assert add(client, s2).status_code == 409 and "Register your group" in mine(client, s2)["block"]

    s3, sup3, _, tid3 = group(client, db, n=3)
    eid = add(client, s3, 100).json()["expenses"][0]["id"]
    for state in (ThesisStatus.completed, ThesisStatus.dropped):
        db.get(Thesis, tid3).status = state
        db.flush()
        assert add(client, s3).status_code == 409
        assert client.put(f"/api/expenses/mine/{eid}", headers=s3, data=fields(200)).status_code == 409
        assert client.delete(f"/api/expenses/mine/{eid}", headers=s3).status_code == 409
        assert decide(client, sup3, eid).status_code == 409
        seen = listing(client, sup3, tid3).json()
        assert len(seen["expenses"]) == 1 and seen["expenses"][0]["can_decide"] is False and "read-only" in seen["block"]
        assert mine(client, s3)["can_add"] is False


def test_budget_cap_warns_then_refuses(client, db):
    s, sup, _, tid = group(client, db)
    coord = auth(client, db, "c@x.com", Role.coordinator)
    assert client.get("/api/expenses/budget", headers=coord).json()["cap"] is None
    assert mine(client, s)["budget"]["status"] == "no_cap"
    assert client.put("/api/expenses/budget", headers=coord, json={"cap": 1000}).json()["cap"] == 1000

    b = add(client, s, 500, category="dataset").json()["budget"]
    assert (b["status"], b["percent_used"], b["warning"]) == ("ok", 50, None)
    b = add(client, s, 350).json()["budget"]
    assert (b["status"], b["committed"], b["remaining"]) == ("near", 850, 150) and "850" in b["warning"]
    assert [(c["category"], c["pending"]) for c in b["by_category"]] == [("dataset", 500), ("printing", 350)]
    res = add(client, s, 200)
    assert res.status_code == 409 and "budget" in res.json()["detail"]
    assert add(client, s, 150).status_code == 201  # exactly the cap is allowed

    last = mine(client, s)["expenses"][0]["id"]
    put = lambda amount: client.put(f"/api/expenses/mine/{last}", headers=s, data=fields(amount)).status_code
    assert (put(150), put(151)) == (200, 409)  # an edit counts its old amount once

    assert decide(client, sup, last, "reject", note="Too high").status_code == 200  # a rejection frees the budget
    b = mine(client, s)["budget"]
    assert (b["committed"], b["status"]) == (850, "near")

    client.put("/api/expenses/budget", headers=coord, json={"cap": 500})  # lowered below what is committed
    b = mine(client, s)["budget"]
    assert (b["status"], b["remaining"]) == ("over", 0) and b["warning"].startswith("Over budget")
    assert add(client, s, 1).status_code == 409
    assert client.delete("/api/expenses/budget", headers=coord).json()["cap"] is None
    assert add(client, s, 1).status_code == 201 and mine(client, s)["budget"]["status"] == "no_cap"

    for h in (s, sup):
        assert client.get("/api/expenses/budget", headers=h).status_code == 403
        assert client.put("/api/expenses/budget", headers=h, json={"cap": 10}).status_code == 403
        assert client.delete("/api/expenses/budget", headers=h).status_code == 403
    assert client.put("/api/expenses/budget", headers=coord, json={"cap": 0}).status_code == 422
    assert client.put("/api/expenses/budget", headers=coord, json={"cap": MAX_CAP + 1}).status_code == 422


def test_only_the_supervisor_decides_and_a_decision_is_final(client, db):
    s, sup, co, tid = group(client, db, co=True)
    eid = add(client, s, 200).json()["expenses"][0]["id"]
    assert client.get("/api/notifications", headers=sup).json()["waiting"]["expenses"] == 1

    assert listing(client, co, tid).json()["expenses"][0]["can_decide"] is False  # a co-supervisor reads only
    assert decide(client, co, eid).status_code == 403
    assert decide(client, s, eid).status_code == 403
    assert decide(client, auth(client, db, "c@x.com", Role.coordinator), eid).status_code == 403
    assert decide(client, auth(client, db, "o@x.com", Role.faculty), eid).status_code == 404
    assert decide(client, sup, 99999).status_code == 404
    assert decide(client, sup, eid, "reject", note="  ").status_code == 422  # a reason is required
    assert decide(client, sup, eid, "reject").status_code == 422

    res = decide(client, sup, eid, "reject", note="Not a thesis cost")
    assert res.status_code == 200 and res.json()["status"] == "rejected"
    assert res.json()["decided_by"]["id"] == me(client, sup)["id"]
    assert decide(client, sup, eid).status_code == 409  # final
    assert client.put(f"/api/expenses/mine/{eid}", headers=s, data=fields(5)).status_code == 409
    assert client.delete(f"/api/expenses/mine/{eid}", headers=s).status_code == 409
    e = mine(client, s)["expenses"][0]
    assert (e["status"], e["decision_note"], e["can_edit"], e["can_delete"]) == ("rejected", "Not a thesis cost", False, False)

    eid2 = add(client, s, 80).json()["expenses"][0]["id"]
    assert decide(client, sup, eid2).json()["status"] == "approved"
    assert "expenses" not in client.get("/api/notifications", headers=sup).json()["waiting"]
    b = mine(client, s)["budget"]
    assert (b["approved"], b["pending"]) == (80, 0)


def test_edit_and_delete_only_while_pending_and_only_in_your_own_group(client, db):
    s, sup, _, _ = group(client, db)
    s2, _, _, _ = group(client, db, n=1)
    eid = add(client, s, 100, receipt=PDF_FILE).json()["expenses"][0]["id"]
    assert receipts_on_disk() == 1

    res = client.put(f"/api/expenses/mine/{eid}", headers=s, data=fields(250, description="Better poster"))
    e = res.json()["expenses"][0]
    assert (e["amount"], e["description"], e["receipt_name"]) == (250, "Better poster", "r.pdf")  # the receipt stays
    assert receipts_on_disk() == 1
    res = client.put(f"/api/expenses/mine/{eid}", headers=s, data=fields(250), files={"receipt": ("b.png", PNG, "image/png")})
    assert res.json()["expenses"][0]["receipt_name"] == "b.png" and receipts_on_disk() == 1  # the old file is gone

    assert client.put(f"/api/expenses/mine/{eid}", headers=s2, data=fields(1)).status_code == 404
    assert client.delete(f"/api/expenses/mine/{eid}", headers=s2).status_code == 404
    assert client.put(f"/api/expenses/mine/{eid}", headers=sup, data=fields(1)).status_code == 403
    assert client.put("/api/expenses/mine/99999", headers=s, data=fields(1)).status_code == 404
    assert client.put(f"/api/expenses/mine/{eid}", headers=s, data=fields(0)).status_code == 422
    assert mine(client, s)["expenses"][0]["amount"] == 250  # a refused edit changes nothing

    res = client.delete(f"/api/expenses/mine/{eid}", headers=s)
    assert res.status_code == 200 and res.json()["expenses"] == [] and receipts_on_disk() == 0
    assert client.delete(f"/api/expenses/mine/{eid}", headers=s).status_code == 404


def test_cost_summary_export(client, db):
    s, sup, _, tid = group(client, db)
    first = add(client, s, 500, category="dataset", description='=HYPERLINK("x")').json()["expenses"][0]["id"]
    add(client, s, 150, description='Poster, "A1"')
    decide(client, sup, first)
    client.put("/api/expenses/budget", headers=auth(client, db, "c@x.com", Role.coordinator), json={"cap": 2000})

    res = client.get("/api/expenses/mine/export", headers=s)
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/csv")
    assert "attachment" in res.headers["content-disposition"] and "expenses-" in res.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(res.content.decode("utf-8-sig"))))
    assert rows[0][:5] == ["Date", "Category", "Description", "Amount (BDT)", "Status"]
    by_description = {r[2]: r for r in rows[1:3]}
    assert by_description["'=HYPERLINK(\"x\")"][3:5] == ["500", "approved"]  # a formula is made plain text
    assert by_description['Poster, "A1"'][3:5] == ["150", "pending"]
    totals = {r[0]: r[3] for r in rows if r and r[0] in ("Approved total", "Waiting for approval", "Budget cap")}
    assert totals == {"Approved total": "500", "Waiting for approval": "150", "Budget cap": "2000"}

    assert client.get(f"/api/expenses/thesis/{tid}/export", headers=sup).status_code == 200
    assert client.get(f"/api/expenses/thesis/{tid}/export", headers=auth(client, db, "o@x.com", Role.faculty)).status_code == 404
    assert client.get(f"/api/expenses/thesis/{tid}/export", headers=auth(client, db, "c2@x.com", Role.coordinator)).status_code == 404
    assert client.get("/api/expenses/mine/export", headers=auth(client, db, "n@x.com")).status_code == 404  # no thesis


def test_the_page_posts_a_multipart_form(client, db):
    # A browser's FormData is always multipart, with or without a file; the other tests mostly send urlencoded fields.
    s, _, _, _ = group(client, db)
    parts = {k: (None, str(v)) for k, v in fields(75, category="dataset").items()}
    res = client.post("/api/expenses/mine", headers=s, files=parts)
    assert res.status_code == 201, res.json()
    e = res.json()["expenses"][0]
    assert (e["amount"], e["category"], e["has_receipt"]) == (75, "dataset", False)
    res = client.put(f"/api/expenses/mine/{e['id']}", headers=s, files={**parts, "receipt": ("r.pdf", PDF, "application/pdf")})
    assert res.status_code == 200 and res.json()["expenses"][0]["receipt_name"] == "r.pdf"
