import pytest

from app.models.user import Role
from tests.helpers import auth, supervised_student, upload

pytestmark = pytest.mark.usefixtures("timelines")


def _latest(client, h):
    return client.get("/api/proposals/mine", headers=h).json()["versions"][0]


def test_supervisor_comments_student_replies_and_decides(client, db):
    h, sup = supervised_student(client, db, "s@x.com")
    upload(client, h)
    v = _latest(client, h)
    assert (v["review_status"], v["threads"]) == ("pending", [])

    url = f"/api/proposals/versions/{v['id']}"
    assert client.post(f"{url}/threads", headers=sup, json={"section": "methodology", "body": "Which dataset?"}).status_code == 204
    assert client.post(f"{url}/threads", headers=h, json={"section": "general", "body": "x"}).status_code == 403
    thread = _latest(client, h)["threads"][0]
    assert (thread["section"], thread["comments"][0]["author_is_student"]) == ("methodology", False)

    assert client.post(f"/api/proposals/threads/{thread['id']}/comments", headers=h, json={"body": "  MNIST  "}).status_code == 204
    assert client.post(f"/api/proposals/threads/{thread['id']}/comments", headers=h, json={"body": "   "}).status_code == 422
    # Asking for changes or rejecting needs a note; approving doesn't.
    assert client.put(f"{url}/review", headers=sup, json={"status": "changes_requested"}).status_code == 422
    assert client.put(f"{url}/review", headers=sup, json={"status": "pending"}).status_code == 422
    assert client.put(f"{url}/review", headers=sup, json={"status": "changes_requested", "note": "Add a timeline"}).status_code == 204
    # A decision is final: the group may already be acting on it.
    assert client.put(f"{url}/review", headers=sup, json={"status": "approved"}).status_code == 409

    v = client.get("/api/theses", headers=sup).json()[0]["versions"][0]
    assert (v["review_status"], v["review_note"]) == ("changes_requested", "Add a timeline")
    assert [c["body"] for c in v["threads"][0]["comments"]] == ["Which dataset?", "MNIST"]

    assert client.post(f"/api/proposals/threads/{thread['id']}/resolve", headers=sup).status_code == 204
    assert client.post(f"/api/proposals/threads/{thread['id']}/resolve", headers=h).status_code == 403
    assert client.post(f"/api/proposals/threads/{thread['id']}/comments", headers=h, json={"body": "more"}).status_code == 409

    # A new upload starts pending; the old version keeps its decision and can no longer be reviewed.
    upload(client, h)
    new, old = client.get("/api/proposals/mine", headers=h).json()["versions"][:2]
    assert (new["review_status"], old["review_status"]) == ("pending", "changes_requested")
    assert client.put(f"{url}/review", headers=sup, json={"status": "approved"}).status_code == 409
    assert client.put(f"/api/proposals/versions/{new['id']}/review", headers=sup, json={"status": "approved"}).status_code == 204
    assert _latest(client, h)["review_status"] == "approved"


def test_only_the_theses_own_reviewers_can_act(client, db):
    h, sup = supervised_student(client, db, "s@x.com")
    upload(client, h)
    v = _latest(client, h)
    other = auth(client, db, "other@x.com", Role.faculty)
    stranger, _ = supervised_student(client, db, "t@x.com")
    url = f"/api/proposals/versions/{v['id']}"
    assert client.put(f"{url}/review", headers=other, json={"status": "approved"}).status_code == 404
    assert client.post(f"{url}/threads", headers=other, json={"section": "general", "body": "hi"}).status_code == 404
    client.post(f"{url}/threads", headers=sup, json={"section": "general", "body": "hi"})
    tid = _latest(client, h)["threads"][0]["id"]
    assert client.post(f"/api/proposals/threads/{tid}/comments", headers=stranger, json={"body": "me too"}).status_code == 404


def test_blank_looking_comments_are_refused(client, db):
    h, sup = supervised_student(client, db, "blank@x.com")
    upload(client, h)
    url = f"/api/proposals/versions/{_latest(client, h)['id']}/threads"
    for body in ("​", " ‍ ", "hi\x1b[2J"):  # zero-width only, joiner only, terminal escape
        assert client.post(url, headers=sup, json={"section": "general", "body": body}).status_code == 422, repr(body)
    assert client.post(url, headers=sup, json={"section": "general", "body": "Line one\nলাইন‌ দুই"}).status_code == 204


def test_student_who_left_the_group_cannot_reply(client, db):
    from app.models.user import User
    from tests.helpers import me

    h, sup = supervised_student(client, db, "left@x.com")
    upload(client, h)
    v = _latest(client, h)
    client.post(f"/api/proposals/versions/{v['id']}/threads", headers=sup, json={"section": "general", "body": "hi"})
    tid = _latest(client, h)["threads"][0]["id"]
    # They sent the supervisor request (thesis.student_id), so they can still read it after leaving.
    db.get(User, me(client, h)["id"]).thesis_id = None
    db.flush()
    assert client.post(f"/api/proposals/threads/{tid}/comments", headers=h, json={"body": "still here"}).status_code == 403


def _thesis(client, db, h):
    from app.models.user import User
    from tests.helpers import me

    return db.get(User, me(client, h)["id"]).thesis


def test_frozen_group_review_is_closed(client, db):
    from datetime import datetime, timezone

    h, sup = supervised_student(client, db, "frozen@x.com")
    upload(client, h)
    v = _latest(client, h)
    url = f"/api/proposals/versions/{v['id']}"
    client.post(f"{url}/threads", headers=sup, json={"section": "general", "body": "hi"})
    tid = _latest(client, h)["threads"][0]["id"]
    _thesis(client, db, h).frozen_at = datetime.now(timezone.utc)
    db.flush()
    mine = client.get("/api/proposals/mine", headers=h).json()
    assert (mine["review_open"], mine["review_version_id"]) == (False, None)
    row = client.get("/api/theses", headers=sup).json()[0]
    assert (row["review_open"], row["review_version_id"]) == (False, None)
    assert client.put(f"{url}/review", headers=sup, json={"status": "approved"}).status_code == 409
    assert client.post(f"{url}/threads", headers=sup, json={"section": "general", "body": "more"}).status_code == 409
    assert client.post(f"/api/proposals/threads/{tid}/comments", headers=h, json={"body": "reply"}).status_code == 409
    assert client.post(f"/api/proposals/threads/{tid}/resolve", headers=sup).status_code == 409


def test_earlier_phase_version_takes_no_decision(client, db):
    from datetime import datetime, timezone

    from app.models.milestone import Phase

    h, sup = supervised_student(client, db, "moved@x.com")
    upload(client, h)
    v = _latest(client, h)
    assert client.get("/api/proposals/mine", headers=h).json()["review_version_id"] == v["id"]
    client.post(f"/api/proposals/versions/{v['id']}/threads", headers=sup, json={"section": "general", "body": "hi"})
    tid = _latest(client, h)["threads"][0]["id"]
    thesis = _thesis(client, db, h)
    thesis.phase, thesis.phase_started_at = Phase.P2, datetime.now(timezone.utc)  # what the rollover does
    db.flush()
    mine = client.get("/api/proposals/mine", headers=h).json()
    assert (mine["review_open"], mine["review_version_id"]) == (True, None)
    row = client.get("/api/theses", headers=sup).json()[0]
    assert (row["review_open"], row["review_version_id"]) == (True, None)
    url = f"/api/proposals/versions/{v['id']}"
    assert client.put(f"{url}/review", headers=sup, json={"status": "rejected", "note": "too late"}).status_code == 409
    assert client.post(f"{url}/threads", headers=sup, json={"section": "general", "body": "more"}).status_code == 409
    # Open comments on the old version still take replies.
    assert client.post(f"/api/proposals/threads/{tid}/comments", headers=h, json={"body": "fixed in P2"}).status_code == 204


def test_decision_and_resolve_made_meanwhile_are_seen(client, db, monkeypatch):
    # Another request (double-click, second tab) commits between this one loading the row and taking the thesis lock.
    from sqlalchemy import text

    from app.services import review_service

    h, sup = supervised_student(client, db, "race@x.com")
    upload(client, h)
    v = _latest(client, h)
    url = f"/api/proposals/versions/{v['id']}"
    client.post(f"{url}/threads", headers=sup, json={"section": "general", "body": "hi"})
    tid = _latest(client, h)["threads"][0]["id"]
    real = review_service._open_thesis

    def meanwhile(db_, user, version):
        db_.connection().execute(text("UPDATE proposal_versions SET review_status = 'rejected', review_note = 'no' WHERE id = :i"), {"i": v["id"]})
        db_.connection().execute(text("UPDATE feedback_threads SET resolved = true WHERE id = :i"), {"i": tid})
        return real(db_, user, version)

    monkeypatch.setattr(review_service, "_open_thesis", meanwhile)
    assert client.put(f"{url}/review", headers=sup, json={"status": "approved"}).status_code == 409
    assert client.post(f"/api/proposals/threads/{tid}/comments", headers=h, json={"body": "late"}).status_code == 409
