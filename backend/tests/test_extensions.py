from datetime import datetime, timedelta, timezone

from sqlalchemy import update

from app.models.milestone import MilestoneTemplate, Phase
from app.models.thesis import Thesis
from app.models.user import Role
from app.services.progress_service import current_semester_id
from tests.helpers import auth, close_registration, roll, supervised_student, upload

REASON = "A family emergency kept two of us away for a week."


def set_due(db, due_at, grace=1):
    # Groups started their phase a month ago, so a deadline already past still holds them.
    db.execute(update(Thesis).values(phase_started_at=datetime.now(timezone.utc) - timedelta(days=30)))
    db.merge(MilestoneTemplate(semester_id=current_semester_id(db), phase=Phase.P1, due_at=due_at, grace_days=grace, penalty_per_day=10))
    db.flush()


def ask(client, h, days=5, reason=REASON):
    return client.post("/api/extensions", headers=h, json={"days": days, "reason": reason})


def p1(client, h):
    return next(m for m in client.get("/api/milestones", headers=h).json()["milestones"] if m["phase"] == "P1")


def test_ask_opinion_decide_moves_only_this_groups_deadline(client, db):
    coord = auth(client, db, "c@x.com", Role.coordinator)
    s, sup = supervised_student(client, db, "s@x.com")
    other, _ = supervised_student(client, db, "o@x.com")
    close_registration(db)
    due = datetime.now(timezone.utc) + timedelta(days=1)
    set_due(db, due)

    assert ask(client, sup).status_code == 403  # students only ask
    assert ask(client, s, days=15).status_code == 422
    assert ask(client, s, reason="short").status_code == 422
    res = ask(client, s)
    assert res.status_code == 201 and res.json()["can_ask"] is False
    assert res.json()["ask_block"] == "Your group already has a request waiting for a decision"
    rid = res.json()["requests"][0]["id"]

    # The supervisor answers first; the coordinator doesn't see it until then.
    assert client.get("/api/notifications", headers=sup).json()["waiting"]["extensions"] == 1
    assert client.get("/api/extensions", headers=coord).json()["requests"] == []
    assert client.post(f"/api/extensions/{rid}/decision", headers=coord, json={"approve": True}).status_code == 404
    row = client.get("/api/extensions", headers=sup).json()["requests"][0]
    assert row["can_give_opinion"] and row["state_label"] == "Waiting for the supervisor"
    res = client.post(f"/api/extensions/{rid}/opinion", headers=sup, json={"supports": True, "note": "Fair"})
    assert res.status_code == 200 and res.json()["requests"][0]["state"] == "coordinator"
    assert client.post(f"/api/extensions/{rid}/opinion", headers=sup, json={"supports": False}).status_code == 404

    row = client.get("/api/extensions", headers=coord).json()["requests"][0]
    assert row["can_decide"] and row["supervisor_supports"] is True and row["supervisor_note"] == "Fair"
    res = client.post(f"/api/extensions/{rid}/decision", headers=coord, json={"approve": True})
    assert res.status_code == 200 and res.json()["requests"][0]["state"] == "approved"

    new_due = datetime.fromisoformat(p1(client, s)["due_at"])
    assert abs(new_due - (due + timedelta(days=5))) < timedelta(seconds=1)
    assert datetime.fromisoformat(p1(client, other)["due_at"]) == due
    # One approved extension per deadline: no stacking past MAX_EXTENSION_DAYS.
    assert client.get("/api/extensions", headers=s).json()["ask_block"] == "Your group already got an extension on its P1 deadline"
    assert ask(client, s).status_code == 409


def test_rejection_keeps_deadline_and_blocks(client, db):
    coord = auth(client, db, "c@x.com", Role.coordinator)
    s, sup = supervised_student(client, db, "s@x.com")
    close_registration(db)

    assert client.get("/api/extensions", headers=s).json()["ask_block"] == "The P1 deadline isn't set yet"
    due = datetime.now(timezone.utc) + timedelta(days=1)
    set_due(db, due)
    rid = ask(client, s).json()["requests"][0]["id"]
    client.post(f"/api/extensions/{rid}/opinion", headers=sup, json={"supports": False})
    assert client.post(f"/api/extensions/{rid}/decision", headers=coord, json={"approve": False}).json()["requests"][0]["state"] == "rejected"
    assert datetime.fromisoformat(p1(client, s)["due_at"]) == due
    assert client.get("/api/extensions", headers=s).json()["can_ask"] is True  # a rejection uses up nothing

    # Once submitted there is nothing to extend.
    assert upload(client, s).status_code == 201
    assert ask(client, s).json()["detail"] == "Your group already submitted P1"


def test_late_group_gets_days_from_approval(client, db):
    coord = auth(client, db, "c@x.com", Role.coordinator)
    s, sup = supervised_student(client, db, "s@x.com")
    close_registration(db)
    set_due(db, datetime.now(timezone.utc) - timedelta(days=3), grace=1)  # grace over: shown frozen, not saved yet

    rid = ask(client, s, days=2).json()["requests"][0]["id"]
    client.post(f"/api/extensions/{rid}/opinion", headers=sup, json={"supports": True})
    client.post(f"/api/extensions/{rid}/decision", headers=coord, json={"approve": True})
    new_due = datetime.fromisoformat(p1(client, s)["due_at"])
    assert new_due > datetime.now(timezone.utc) + timedelta(days=1, hours=23)
    assert upload(client, s).status_code == 201  # the extension lifted the freeze


def test_open_requests_lapse_at_rollover(client, db):
    coord = auth(client, db, "c@x.com", Role.coordinator)
    s, sup = supervised_student(client, db, "s@x.com")
    close_registration(db)
    set_due(db, datetime.now(timezone.utc) - timedelta(days=3), grace=1)
    assert ask(client, s).status_code == 201  # never answered
    assert roll(client, coord).status_code in (200, 201)
    assert client.get("/api/extensions", headers=sup).json()["requests"][0]["state"] == "lapsed"


def test_no_extension_into_a_closed_phase(client, db):
    # Uploads are refused while the phase is closed, so more time there would only freeze the group again.
    coord = auth(client, db, "c@x.com", Role.coordinator)
    s, sup = supervised_student(client, db, "s@x.com")
    close_registration(db)
    set_due(db, datetime.now(timezone.utc) - timedelta(days=3))  # missed: grace is over, so P1 can be closed
    rid = ask(client, s).json()["requests"][0]["id"]
    client.post(f"/api/extensions/{rid}/opinion", headers=sup, json={"supports": True})
    assert client.patch("/api/semesters/current/steps/P1", headers=coord, json={"is_open": False}).status_code == 200

    res = client.post(f"/api/extensions/{rid}/decision", headers=coord, json={"approve": True})
    assert res.status_code == 409 and "closed" in res.json()["detail"]
    assert client.get("/api/extensions", headers=s).json()["ask_block"] == "Your group already has a request waiting for a decision"
    client.post(f"/api/extensions/{rid}/decision", headers=coord, json={"approve": False})
    assert client.get("/api/extensions", headers=s).json()["ask_block"] == "Uploads for P1 are closed by the coordinator right now"
