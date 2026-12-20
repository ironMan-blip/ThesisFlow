from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, update

from app.models.thesis import Thesis, ThesisStatus
from app.models.user import Role, User
from app.models.work_log import WorkLog
from app.services.work_log_service import today, week_start
from tests.helpers import ask_supervisor, auth, form_group, make_group, me


def this_week() -> date:
    return week_start(today())


def weeks_ago(n: int) -> date:
    return this_week() - timedelta(weeks=n)


def body(**over):
    return {"week_of": this_week().isoformat(), "hours": 10, "description": "Wrote the literature review.", **over}


def group(client, db, co=False):
    """An active thesis group. Returns (student, supervisor, co-supervisor or None, thesis id).
    Teammates are detached so quiet counts are about this one student; test_every_group_member_is_listed covers groups."""
    s = auth(client, db, "s@x.com")
    sup = auth(client, db, "sup@x.com", Role.faculty)
    form_group(client, db, s, sup)
    assert client.post("/api/theses/mine/register", headers=s).status_code == 200
    lead = db.get(User, me(client, s)["id"])
    tid = lead.thesis_id
    db.execute(update(User).where(User.thesis_id == tid, User.id != lead.id).values(thesis_id=None))
    co_h = None
    if co:
        co_h = auth(client, db, "co@x.com", Role.faculty)
        t = db.get(Thesis, tid)
        t.co_supervisor_id, t.co_supervisor_accepted, t.co_supervisor_approved = me(client, co_h)["id"], True, True
    db.flush()
    db.expire_all()
    return s, sup, co_h, tid


def log(client, h, **over):
    return client.post("/api/work-logs/mine", headers=h, json=body(**over))


def age_group(db, tid, days=60):
    """Make the group older, so past weeks can be logged and quiet time can pass."""
    db.get(Thesis, tid).created_at = datetime.now(timezone.utc) - timedelta(days=days)
    db.flush()


def quiet(client, h):
    return client.get("/api/work-logs/quiet", headers=h)


def test_week_starts_on_saturday():
    # Sat 14 Nov 2026 .. Fri 20 Nov 2026 is one week.
    assert week_start(date(2026, 11, 14)) == date(2026, 11, 14)
    assert week_start(date(2026, 11, 15)) == date(2026, 11, 14)  # Sunday
    assert week_start(date(2026, 11, 20)) == date(2026, 11, 14)  # Friday
    assert week_start(date(2026, 11, 21)) == date(2026, 11, 21)  # next Saturday


def test_student_logs_a_week_and_the_right_people_see_it(client, db):
    s, sup, _, tid = group(client, db)
    res = log(client, s, hours=12.5)
    assert res.status_code == 201, res.json()
    entry = res.json()
    assert entry["hours"] == 12.5 and entry["can_edit"] is True
    assert entry["week_start"] == this_week().isoformat()
    assert entry["week_end"] == (this_week() + timedelta(days=6)).isoformat()
    assert entry["student"]["id"] == me(client, s)["id"]

    mine = client.get("/api/work-logs/mine", headers=s).json()
    assert [x["id"] for x in mine["logs"]] == [entry["id"]]
    assert mine["members"][0]["total_hours"] == 12.5 and mine["members"][0]["weeks_logged"] == 1

    listing = client.get(f"/api/work-logs/thesis/{tid}", headers=sup).json()
    assert [x["id"] for x in listing["logs"]] == [entry["id"]]
    assert (listing["can_log"], listing["logs"][0]["can_edit"]) == (False, False)

    coord = auth(client, db, "c@x.com", Role.coordinator)
    assert client.get(f"/api/work-logs/thesis/{tid}", headers=coord).status_code == 404  # never sees single theses
    assert log(client, sup).status_code == 403
    assert log(client, coord).status_code == 403

    outsider = auth(client, db, "other@x.com", Role.faculty)
    assert client.get(f"/api/work-logs/thesis/{tid}", headers=outsider).status_code == 404
    other_student = auth(client, db, "o@x.com")
    assert client.get(f"/api/work-logs/thesis/{tid}", headers=other_student).status_code == 404
    assert client.get("/api/work-logs/mine", headers=other_student).json()["thesis"] is None
    assert client.get("/api/work-logs/mine", headers=sup).status_code == 403


def test_any_day_in_the_week_counts_and_a_week_can_only_be_logged_once(client, db):
    s, _, _, _ = group(client, db)
    friday = this_week() + timedelta(days=6)
    first = log(client, s, week_of=friday.isoformat())
    assert first.status_code == 201 and first.json()["week_start"] == this_week().isoformat()
    again = log(client, s, week_of=this_week().isoformat())
    assert again.status_code == 409 and "Edit" in again.json()["detail"]  # a double click


def test_validation(client, db):
    s, _, _, tid = group(client, db)
    assert log(client, s, hours=0).status_code == 422
    assert log(client, s, hours=-1).status_code == 422
    assert log(client, s, hours=100.5).status_code == 422
    assert log(client, s, hours=7.3).status_code == 422  # not a multiple of 0.5
    assert log(client, s, hours="lots").status_code == 422
    assert log(client, s, description="   ").status_code == 422
    assert log(client, s, description="x" * 2001).status_code == 422
    assert log(client, s, week_of="not a date").status_code == 422
    future = (this_week() + timedelta(days=7)).isoformat()
    assert log(client, s, week_of=future).status_code == 422  # hasn't started
    assert log(client, s, week_of=weeks_ago(1).isoformat()).status_code == 422  # before the group was formed
    assert log(client, s, hours=100, description="x" * 2000).status_code == 201  # the limits themselves are fine
    age_group(db, tid)
    assert log(client, s, hours=0.5, week_of=weeks_ago(3).isoformat()).status_code == 201


def test_edit_and_delete_are_for_the_owner_only(client, db):
    s, sup, _, tid = group(client, db)
    entry = log(client, s).json()

    res = client.put(f"/api/work-logs/{entry['id']}", headers=s, json={"hours": 4, "description": "Edited"})
    assert res.status_code == 200, res.json()
    assert (res.json()["hours"], res.json()["description"]) == (4, "Edited")
    assert res.json()["week_start"] == entry["week_start"]  # the week itself never changes
    bad = client.put(f"/api/work-logs/{entry['id']}", headers=s, json={"hours": 0, "description": "x"})
    assert bad.status_code == 422

    assert client.put(f"/api/work-logs/{entry['id']}", headers=sup, json={"hours": 1, "description": "x"}).status_code == 403
    assert client.delete(f"/api/work-logs/{entry['id']}", headers=sup).status_code == 403
    other = auth(client, db, "o@x.com")
    assert client.put(f"/api/work-logs/{entry['id']}", headers=other, json={"hours": 1, "description": "x"}).status_code == 404
    assert client.delete(f"/api/work-logs/{entry['id']}", headers=other).status_code == 404

    assert client.delete(f"/api/work-logs/{entry['id']}", headers=s).status_code == 204
    assert client.delete(f"/api/work-logs/{entry['id']}", headers=s).status_code == 404
    assert client.put(f"/api/work-logs/{entry['id']}", headers=s, json={"hours": 1, "description": "x"}).status_code == 404
    assert client.get(f"/api/work-logs/thesis/{tid}", headers=sup).json()["logs"] == []
    assert log(client, s).status_code == 201  # the week is free again


def test_missing_weeks_and_can_log(client, db):
    s, _, _, tid = group(client, db)
    state = client.get("/api/work-logs/mine", headers=s).json()
    assert state["missing_weeks"] == [this_week().isoformat()] and state["can_log"] is True
    assert state["current_week_start"] == this_week().isoformat()

    log(client, s)
    state = client.get("/api/work-logs/mine", headers=s).json()
    assert (state["missing_weeks"], state["can_log"]) == ([], False)
    assert state["log_block"] == "You have logged every week so far"

    age_group(db, tid, days=56)  # formed exactly 8 weeks ago
    state = client.get("/api/work-logs/mine", headers=s).json()
    assert state["missing_weeks"][0] == weeks_ago(1).isoformat() and len(state["missing_weeks"]) == 8
    assert state["missing_weeks"][-1] == weeks_ago(8).isoformat()
    assert state["can_log"] is True


def test_pending_group_has_no_work_log(client, db):
    s = auth(client, db, "s@x.com")
    sup = auth(client, db, "sup@x.com", Role.faculty)
    tid = ask_supervisor(client, db, s, sup).json()["thesis"]["id"]
    assert log(client, s).status_code == 404
    mine = client.get("/api/work-logs/mine", headers=s).json()
    assert (mine["thesis"], mine["logs"], mine["can_log"]) == (None, [], False)
    assert client.get(f"/api/work-logs/thesis/{tid}", headers=sup).status_code == 404


def test_archived_or_completed_thesis_log_is_read_only(client, db):
    s, sup, _, tid = group(client, db)
    entry = log(client, s).json()
    for state in (ThesisStatus.completed, ThesisStatus.dropped):
        db.get(Thesis, tid).status = state
        db.flush()
        assert client.put(f"/api/work-logs/{entry['id']}", headers=s, json={"hours": 1, "description": "x"}).status_code == 409
        assert client.delete(f"/api/work-logs/{entry['id']}", headers=s).status_code == 409
        assert log(client, s).status_code == 409
        listing = client.get(f"/api/work-logs/thesis/{tid}", headers=sup).json()
        assert len(listing["logs"]) == 1 and listing["logs"][0]["can_edit"] is False  # still readable
        mine = client.get("/api/work-logs/mine", headers=s).json()
        assert mine["can_log"] is False and "read-only" in mine["log_block"]


def test_quiet_member_is_flagged_after_two_empty_weeks(client, db):
    s, sup, _, tid = group(client, db)
    coord = auth(client, db, "c@x.com", Role.coordinator)

    # The week the group was formed never counts, nor does the running week.
    assert quiet(client, sup).json() == []
    age_group(db, tid, days=7)  # 0 whole empty weeks since it formed
    assert quiet(client, sup).json() == []
    age_group(db, tid, days=14)  # 1 whole empty week
    assert quiet(client, sup).json() == []

    age_group(db, tid, days=21)  # 2 whole empty weeks: flagged
    flagged = quiet(client, sup).json()
    assert len(flagged) == 1
    assert (flagged[0]["thesis_id"], flagged[0]["student"]["id"]) == (tid, me(client, s)["id"])
    assert flagged[0]["missed_weeks"] >= 2 and flagged[0]["last_logged_week"] is None
    assert "No work logged for" in flagged[0]["quiet_note"]
    assert quiet(client, coord).status_code == 403

    listing = client.get(f"/api/work-logs/thesis/{tid}", headers=sup).json()
    assert listing["members"][0]["quiet"] is True and listing["members"][0]["quiet_note"]

    # Not for students, and not for faculty who don't supervise this thesis.
    assert quiet(client, s).status_code == 403
    outsider = auth(client, db, "other@x.com", Role.faculty)
    assert quiet(client, outsider).json() == []

    # Logging a recent week clears the flag.
    assert log(client, s, week_of=weeks_ago(1).isoformat()).status_code == 201
    assert quiet(client, sup).json() == []
    assert client.get(f"/api/work-logs/thesis/{tid}", headers=sup).json()["members"][0]["quiet"] is False


@pytest.mark.parametrize("last_logged_weeks_ago, is_quiet", [(0, False), (1, False), (2, False), (3, True), (6, True)])
def test_quiet_is_counted_from_the_last_logged_week(client, db, last_logged_weeks_ago, is_quiet):
    s, sup, _, tid = group(client, db)
    age_group(db, tid)
    assert log(client, s, week_of=weeks_ago(last_logged_weeks_ago).isoformat()).status_code == 201
    # Last log n weeks ago leaves n-1 whole empty weeks; the running week never counts. Two or more flags the member.
    assert bool(quiet(client, sup).json()) is is_quiet
    member = client.get(f"/api/work-logs/thesis/{tid}", headers=sup).json()["members"][0]
    assert member["quiet"] is is_quiet and member["missed_weeks"] == max(0, last_logged_weeks_ago - 1)


def test_finished_theses_are_never_flagged(client, db):
    s, sup, _, tid = group(client, db)
    age_group(db, tid)
    assert len(quiet(client, sup).json()) == 1
    for state in (ThesisStatus.completed, ThesisStatus.dropped):
        db.get(Thesis, tid).status = state
        db.flush()
        assert quiet(client, sup).json() == []


def test_accepted_co_supervisor_can_read_but_not_log(client, db):
    s, _, co, tid = group(client, db, co=True)
    log(client, s)
    assert len(client.get(f"/api/work-logs/thesis/{tid}", headers=co).json()["logs"]) == 1
    assert log(client, co).status_code == 403
    age_group(db, tid, days=28)
    assert quiet(client, co).json() == []  # logged this week, so not quiet
    db.execute(delete(WorkLog))
    assert [q["thesis_id"] for q in quiet(client, co).json()] == [tid]  # accepted co-supervisors get the flags too


def test_every_group_member_is_listed(client, db):
    s = auth(client, db, "s@x.com")
    sup = auth(client, db, "sup@x.com", Role.faculty)
    form_group(client, db, s, sup)
    assert client.post("/api/theses/mine/register", headers=s).status_code == 200
    ids = sorted(m.user_id for m in make_group(client, db, s).members)
    assert log(client, s).status_code == 201
    mine = client.get("/api/work-logs/mine", headers=s).json()
    assert sorted(m["student"]["id"] for m in mine["members"]) == ids
    age_group(db, mine["thesis"]["id"], days=21)
    # The two teammates never logged; the student who did is not flagged.
    assert sorted(q["student"]["id"] for q in quiet(client, sup).json()) == [i for i in ids if i != me(client, s)["id"]]
