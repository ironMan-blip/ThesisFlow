import pytest

from app.models.rubric import Rubric
from app.models.user import Role
from tests.helpers import auth, me


def crit(name="Method", weight=50, description=""):
    return {"name": name, "description": description, "weight": weight}


def rubric(*criteria):
    return {"criteria": list(criteria) or [crit("Method", 40), crit("Results", 35), crit("Writing", 25)]}


def put(client, h, phase="P1", body=None):
    return client.put(f"/api/rubrics/{phase}", headers=h, json=rubric() if body is None else body)


def listing(client, h):
    res = client.get("/api/rubrics", headers=h)
    assert res.status_code == 200, res.json()
    return res.json()


@pytest.fixture()
def coord(client, db):
    return auth(client, db, "c@x.com", Role.coordinator)


def test_coordinator_makes_a_rubric_and_everyone_can_read_it(client, db, coord):
    res = put(client, coord)
    assert res.status_code == 200, res.json()
    r = res.json()
    assert (r["phase"], r["is_set"], r["version"], r["total_weight"]) == ("P1", True, 1, 100)
    assert [(c["name"], c["weight"]) for c in r["criteria"]] == [("Method", 40), ("Results", 35), ("Writing", 25)]
    assert r["updated_by"]["id"] == me(client, coord)["id"]

    student = auth(client, db, "s@x.com")
    faculty = auth(client, db, "f@x.com", Role.faculty)
    for h, can_edit in ((student, False), (faculty, False), (coord, True)):
        data = listing(client, h)
        assert data["can_edit"] is can_edit
        assert [x["phase"] for x in data["rubrics"]] == ["P1", "P2", "P3"]
        assert [x["is_set"] for x in data["rubrics"]] == [True, False, False]
        assert [c["name"] for c in data["rubrics"][0]["criteria"]] == ["Method", "Results", "Writing"]  # order kept
    assert client.get("/api/rubrics").status_code == 401


def test_only_the_coordinator_changes_rubrics(client, db, coord):
    put(client, coord)
    student = auth(client, db, "s@x.com")
    faculty = auth(client, db, "f@x.com", Role.faculty)
    for h in (student, faculty):
        assert put(client, h).status_code == 403
        assert client.delete("/api/rubrics/P1", headers=h).status_code == 403
    assert put(client, {}).status_code == 401
    assert listing(client, coord)["rubrics"][0]["version"] == 1  # nothing changed


def test_weights_must_add_up_to_100(client, db, coord):
    res = put(client, coord, body=rubric(crit("A", 50), crit("B", 49)))
    assert res.status_code == 422 and "add up to 99" in res.json()["detail"] and "100" in res.json()["detail"]
    assert put(client, coord, body=rubric(crit("A", 60), crit("B", 41))).status_code == 422
    assert put(client, coord, body=rubric(crit("A", 100))).status_code == 200  # one criterion worth everything
    assert listing(client, coord)["rubrics"][0]["total_weight"] == 100


def test_input_is_checked(client, db, coord):
    bad = [
        {"criteria": []},
        {"criteria": [crit("A", 0), crit("B", 100)]},
        {"criteria": [crit("A", -5), crit("B", 105)]},
        {"criteria": [crit("A", 101)]},
        {"criteria": [crit("A", 10.5), crit("B", 89.5)]},
        {"criteria": [crit("A", "lots")]},
        {"criteria": [crit("   ", 100)]},
        {"criteria": [crit("x" * 101, 100)]},
        {"criteria": [crit("A", 100, "d" * 501)]},
        {"criteria": [crit("Method", 50), crit(" method ", 50)]},  # same name, ignoring case and spaces
        {"criteria": [crit(f"C{i}", 1) for i in range(16)]},  # too many
        {},
    ]
    for body in bad:
        assert put(client, coord, body=body).status_code == 422, body
    assert client.put("/api/rubrics/P4", headers=coord, json=rubric()).status_code == 422
    assert listing(client, coord)["rubrics"][0]["is_set"] is False  # nothing was saved


def test_limits_themselves_are_allowed_and_text_is_trimmed(client, db, coord):
    many = [crit(f"C{i}", 7) for i in range(14)] + [crit("Last", 2)]  # 15 criteria, 98 + 2
    assert put(client, coord, body={"criteria": many}).status_code == 200
    body = rubric(crit("  Method  ", 60, "  How it was done  "), crit("n" * 100, 40, "d" * 500))
    r = put(client, coord, "P2", body).json()
    assert (r["criteria"][0]["name"], r["criteria"][0]["description"]) == ("Method", "How it was done")


def test_changing_a_rubric_replaces_the_criteria_and_raises_the_version(client, db, coord):
    first = put(client, coord).json()
    second = put(client, coord, body=rubric(crit("Novelty", 70), crit("Writing", 30))).json()
    assert second["version"] == 2
    assert [(c["name"], c["weight"]) for c in second["criteria"]] == [("Novelty", 70), ("Writing", 30)]
    assert not {c["id"] for c in first["criteria"]} & {c["id"] for c in second["criteria"]}
    # Only the new criteria are left in the table.
    assert [c.name for c in db.get(Rubric, "P1").criteria] == ["Novelty", "Writing"]

    # Reordering counts as a change; the order is part of the mark sheet.
    third = put(client, coord, body=rubric(crit("Writing", 30), crit("Novelty", 70))).json()
    assert third["version"] == 3 and [c["name"] for c in third["criteria"]] == ["Writing", "Novelty"]


def test_saving_the_same_rubric_again_changes_nothing(client, db, coord):
    first = put(client, coord).json()
    again = put(client, coord)  # a double click
    assert again.status_code == 200
    assert again.json()["version"] == 1
    assert [c["id"] for c in again.json()["criteria"]] == [c["id"] for c in first["criteria"]]
    # Surrounding spaces are trimmed first, so this is the same rubric too.
    spaced = rubric(crit(" Method ", 40), crit("Results", 35), crit("Writing", 25))
    assert put(client, coord, body=spaced).json()["version"] == 1


def test_phases_are_independent(client, db, coord):
    put(client, coord, "P1")
    put(client, coord, "P3", rubric(crit("Defense", 100)))
    data = listing(client, coord)["rubrics"]
    assert [(r["phase"], r["is_set"], r["version"]) for r in data] == [("P1", True, 1), ("P2", False, 0), ("P3", True, 1)]
    assert data[1]["criteria"] == [] and data[1]["updated_by"] is None
    put(client, coord, "P1", rubric(crit("Only", 100)))
    assert listing(client, coord)["rubrics"][2]["version"] == 1  # P3 untouched


def test_delete_a_rubric(client, db, coord):
    put(client, coord)
    assert client.delete("/api/rubrics/P1", headers=coord).status_code == 204
    assert listing(client, coord)["rubrics"][0]["is_set"] is False
    assert client.delete("/api/rubrics/P1", headers=coord).status_code == 404
    assert client.delete("/api/rubrics/P2", headers=coord).status_code == 404  # never made
    assert put(client, coord).json()["version"] == 1  # starts again from version 1


def test_deleting_the_coordinator_account_keeps_the_rubric(client, db, coord):
    put(client, coord)
    from app.models.user import User

    db.delete(db.get(User, me(client, coord)["id"]))
    db.flush()
    other = auth(client, db, "f@x.com", Role.faculty)
    r = listing(client, other)["rubrics"][0]
    assert r["is_set"] is True and r["updated_by"] is None
