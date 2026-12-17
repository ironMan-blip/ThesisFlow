from app.models.user import Role
from tests.helpers import auth


def test_coordinator_creates_semester_and_toggles_all_steps(client, db):
    coord = auth(client, db, "c@x.com", Role.coordinator)
    student = auth(client, db, "s@x.com", Role.student)

    # Students cannot create semesters or toggle steps
    assert client.post("/api/semesters", headers=student, json={"name": "Fall 2026"}).status_code == 403
    assert client.patch("/api/semesters/current/steps/defense", headers=student, json={"is_open": True}).status_code == 403

    # Coordinator creates a new semester with custom initial step states
    res = client.post(
        "/api/semesters",
        headers=coord,
        json={
            "name": "Fall 2026",
            "form_group_open": True,
            "pick_supervisor_open": False,
            "p1_open": True,
            "p2_open": False,
            "p3_open": False,
            "defense_open": False,
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body["name"] == "Fall 2026"
    assert body["form_group_open"] is True
    assert body["pick_supervisor_open"] is False
    assert body["defense_open"] is False
    assert [s["key"] for s in body["steps"]] == ["form_group", "pick_supervisor", "P1", "P2", "P3", "defense"]

    # Toggle each step open and closed
    for step in ("form_group", "pick_supervisor", "P1", "P2", "P3", "defense"):
        opened = client.patch(f"/api/semesters/current/steps/{step}", headers=coord, json={"is_open": True})
        assert opened.status_code == 200
        steps_map = {s["key"]: s["is_open"] for s in opened.json()["steps"]}
        assert steps_map[step] is True

        closed = client.patch(f"/api/semesters/current/steps/{step}", headers=coord, json={"is_open": False})
        assert closed.status_code == 200
        steps_map = {s["key"]: s["is_open"] for s in closed.json()["steps"]}
        assert steps_map[step] is False

    # Invalid step key returns 422
    assert client.patch("/api/semesters/current/steps/invalid_step", headers=coord, json={"is_open": True}).status_code == 422


def test_closing_steps_blocks_student_actions(client, db, timelines):
    coord = auth(client, db, "c@x.com", Role.coordinator)
    s1 = auth(client, db, "s1@x.com", Role.student)

    # Close group formation -> creating a group returns 409
    assert client.patch("/api/semesters/current/steps/form_group", headers=coord, json={"is_open": False}).status_code == 200
    res = client.post("/api/groups/mine", headers=s1, json={"name": "Blocked Team"})
    assert res.status_code == 409
    assert "closed" in res.json()["detail"].lower()

    # Re-open group formation -> creating a group succeeds
    assert client.patch("/api/semesters/current/steps/form_group", headers=coord, json={"is_open": True}).status_code == 200
    assert client.post("/api/groups/mine", headers=s1, json={"name": "Allowed Team"}).status_code == 201

def test_a_phase_cant_close_while_its_deadline_runs(client, db, timelines):
    # A closed phase refuses uploads, but a missed deadline still freezes the group, so closing must wait.
    from tests.helpers import supervised_student, upload

    coord = auth(client, db, "c@x.com", Role.coordinator)
    s, _ = supervised_student(client, db, "s@x.com")
    res = client.patch("/api/semesters/current/steps/P1", headers=coord, json={"is_open": False})
    assert res.status_code == 409 and "P1 deadline is still running" in res.json()["detail"]
    res = client.patch("/api/semesters/current/steps", headers=coord, json={"P1": False})
    assert res.status_code == 409
    assert upload(client, s).status_code == 201  # still open
    # No group in P2: it closes, and then takes no deadline until it is opened again.
    assert client.patch("/api/semesters/current/steps/P2", headers=coord, json={"is_open": False}).status_code == 200
    semester_id = client.get("/api/milestones", headers=coord).json()["current_semester_id"]
    body = {"due_local": "2099-01-01T23:59", "grace_days": 0, "penalty_per_day": 0, "semester_id": semester_id}
    res = client.put("/api/milestones/P2", headers=coord, json=body)
    assert res.status_code == 409 and "P2 is closed" in res.json()["detail"]
    assert client.patch("/api/semesters/current/steps/P2", headers=coord, json={"is_open": True}).status_code == 200
    assert client.put("/api/milestones/P2", headers=coord, json=body).status_code == 200


def test_a_new_semester_cant_start_with_a_running_phase_closed(client, db, timelines):
    # Checked before the rollover: a group that hasn't submitted keeps its running deadline into the new semester.
    from tests.helpers import supervised_student

    coord = auth(client, db, "c@x.com", Role.coordinator)
    supervised_student(client, db, "s@x.com")
    res = client.post("/api/semesters", headers=coord, json={"name": "Spring 2027", "p1_open": False})
    assert res.status_code == 409 and "P1 deadline is still running" in res.json()["detail"]
    assert client.post("/api/semesters", headers=coord, json={"name": "Spring 2027", "p2_open": False}).status_code == 201
