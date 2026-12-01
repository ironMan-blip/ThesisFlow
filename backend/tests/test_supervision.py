from datetime import timedelta

from sqlalchemy import update

from app.models.supervision import REPLY_DAYS, REPLY_WINDOW, RequestState, SupervisionSettings, SupervisorRequest
from app.models.user import Role
from app.services import supervision_service
from tests.helpers import REASON, auth, form_group, make_group, me, run_deletions_due


def fac(client, db, name):
    return auth(client, db, f"{name}@x.com", Role.faculty)


def pid(client, h):
    return me(client, h)["id"]


def request(client, db, s, first, *backups):
    make_group(client, db, s)
    return client.post(
        "/api/theses/mine", headers=s, json={"supervisor_id": pid(client, first), "backup_ids": [pid(client, b) for b in backups]}
    )


def mine(client, h):
    return client.get("/api/theses/mine", headers=h).json()


def inbox(client, h):
    return client.get("/api/theses/requests", headers=h).json()


def answer(client, h, tid, yes):
    return client.post(f"/api/theses/requests/{tid}/{'accept' if yes else 'decline'}", headers=h).status_code


def states(client, s):
    return [(c["rank"], c["state"], c["note"]) for c in mine(client, s)["choices"]]


def silence(db):
    """Nobody being asked has answered for longer than the reply window; then the background job runs."""
    db.execute(update(SupervisorRequest).where(SupervisorRequest.state == RequestState.asked).values(
        asked_at=SupervisorRequest.asked_at - REPLY_WINDOW - timedelta(minutes=1)))
    db.flush()
    db.expire_all()
    return supervision_service.advance_overdue(db)


def allocation(client, h):
    return client.get("/api/supervision/allocation", headers=h)


def set_default(client, coord, n):
    res = client.put("/api/supervision/limit", headers=coord, json={"limit": n})
    assert res.status_code == 200, res.json()
    return res.json()


def test_choices_are_asked_one_at_a_time_in_order(client, db):
    a, b, c = fac(client, db, "a"), fac(client, db, "b"), fac(client, db, "c")
    s = auth(client, db, "s@x.com")
    res = request(client, db, s, a, b, c)
    assert res.status_code == 201, res.json()
    state = res.json()
    tid = state["thesis"]["id"]
    assert state["thesis"]["supervisor"]["id"] == pid(client, a) and state["in_queue"] is False
    assert states(client, s) == [(1, "asked", ""), (2, "waiting", ""), (3, "waiting", "")]
    assert state["choices"][0]["reply_by"] is not None and state["choices"][1]["reply_by"] is None

    first = inbox(client, a)
    assert [(r["id"], r["rank"], r["slot"]) for r in first] == [(tid, 1, "supervisor")] and first[0]["reply_by"]
    assert inbox(client, b) == [] and inbox(client, c) == []  # only the one being asked sees it
    assert client.get("/api/auth/me/counts", headers=b).json() == {"theses": 0}

    assert supervision_service.advance_overdue(db) == 0  # nobody is late yet
    assert answer(client, a, tid, False) == 204
    assert states(client, s) == [(1, "declined", ""), (2, "asked", ""), (3, "waiting", "")]
    assert [(r["id"], r["rank"]) for r in inbox(client, b)] == [(tid, 2)] and inbox(client, a) == []
    assert answer(client, a, tid, True) == 404  # a declined choice can't answer again

    assert silence(db) == 1  # the second choice never answers
    assert states(client, s) == [(1, "declined", ""), (2, "expired", ""), (3, "asked", "")]
    assert mine(client, s)["thesis"]["supervisor"]["id"] == pid(client, c)
    assert answer(client, b, tid, True) == 404

    assert answer(client, c, tid, True) == 204
    t = mine(client, s)["thesis"]
    assert (t["status"], t["supervisor"]["id"]) == ("formed", pid(client, c)) and mine(client, s)["choices"] == []


def test_a_group_nobody_takes_waits_in_the_queue_and_can_start_over(client, db):
    a, b = fac(client, db, "a"), fac(client, db, "b")
    s = auth(client, db, "s@x.com")
    tid = request(client, db, s, a, b).json()["thesis"]["id"]
    answer(client, a, tid, False)
    answer(client, b, tid, False)
    state = mine(client, s)
    assert (state["thesis"]["status"], state["thesis"]["supervisor"], state["in_queue"], state["can_cancel"]) == ("pending", None, True, True)
    assert states(client, s) == [(1, "declined", ""), (2, "declined", "")]
    assert inbox(client, a) == inbox(client, b) == []
    assert client.get("/api/theses", headers=a).json() == []  # a queued group is not their thesis

    assert client.delete("/api/theses/mine", headers=s).json()["thesis"] is None  # cancel to choose again
    assert request(client, db, s, a).status_code == 201


def test_a_request_is_checked(client, db):
    a, b, c, d = (fac(client, db, n) for n in "abcd")
    s = auth(client, db, "s@x.com")
    other = auth(client, db, "o@x.com")
    assert request(client, db, s, a, a).status_code == 422  # the same supervisor twice
    assert request(client, db, s, a, b, a).status_code == 422
    assert request(client, db, s, a, b, c, d).status_code == 422  # three backups is one too many
    assert request(client, db, s, other).status_code == 422  # a student is no supervisor
    assert request(client, db, s, a, other).status_code == 422
    assert mine(client, s)["thesis"] is None  # nothing was made
    assert request(client, db, s, a).status_code == 201  # one choice still works


def test_full_supervisors_are_skipped(client, db):
    coord = auth(client, db, "coord@x.com", Role.coordinator)
    a, b, c = fac(client, db, "a"), fac(client, db, "b"), fac(client, db, "c")
    s1, s2, s3, s4, s5 = (auth(client, db, f"s{i}@x.com") for i in range(1, 6))
    set_default(client, coord, 1)

    t1 = request(client, db, s1, a, b).json()["thesis"]["id"]
    t2 = request(client, db, s2, a, b).json()["thesis"]["id"]
    assert [r["id"] for r in inbox(client, a)] == [t1, t2]  # both asked A first
    assert answer(client, a, t1, True) == 204  # A is now at their limit
    assert states(client, s2) == [(1, "skipped", "full"), (2, "asked", "")]  # the other group moved on at once
    assert inbox(client, a) == [] and [r["id"] for r in inbox(client, b)] == [t2]

    state = request(client, db, s3, a, c).json()  # A is full when asked
    assert states(client, s3) == [(1, "skipped", "full"), (2, "asked", "")]
    assert state["thesis"]["supervisor"]["id"] == pid(client, c)
    state = request(client, db, s4, a).json()  # the only choice is full: straight to the queue
    assert (state["in_queue"], state["thesis"]["supervisor"]) == (True, None)

    make_group(client, db, s5)
    options = {o["id"]: o for o in mine(client, s5)["supervisor_options"]}
    assert (options[pid(client, a)]["full"], options[pid(client, a)]["load"], options[pid(client, a)]["limit"]) == (True, 1, 1)
    assert options[pid(client, b)]["full"] is False


def test_limits_can_be_set_per_supervisor_and_lowered_while_groups_wait(client, db):
    coord = auth(client, db, "coord@x.com", Role.coordinator)
    a, b = fac(client, db, "a"), fac(client, db, "b")
    s1, s2 = auth(client, db, "s1@x.com"), auth(client, db, "s2@x.com")
    set_default(client, coord, 2)
    t1 = request(client, db, s1, a, b).json()["thesis"]["id"]
    t2 = request(client, db, s2, a, b).json()["thesis"]["id"]
    assert answer(client, a, t1, True) == 204
    assert [r["id"] for r in inbox(client, a)] == [t2]  # 1 of 2: still room

    res = client.put(f"/api/supervision/faculty/{pid(client, a)}/limit", headers=coord, json={"limit": 1})
    assert res.status_code == 200
    row = next(r for r in res.json()["supervisors"] if r["id"] == pid(client, a))
    assert (row["limit"], row["has_override"], row["load"], row["full"]) == (1, True, 1, True)
    assert states(client, s2) == [(1, "skipped", "full"), (2, "asked", "")]  # lowering it moved the waiting group on

    res = client.delete(f"/api/supervision/faculty/{pid(client, a)}/limit", headers=coord)
    row = next(r for r in res.json()["supervisors"] if r["id"] == pid(client, a))
    assert (row["limit"], row["has_override"], row["full"]) == (2, False, False)  # the default applies again

    assert client.delete("/api/supervision/limit", headers=coord).json()["default_limit"] is None
    assert next(r for r in allocation(client, coord).json()["supervisors"] if r["id"] == pid(client, a))["limit"] is None

    for bad in (0, -1, 51):
        assert client.put("/api/supervision/limit", headers=coord, json={"limit": bad}).status_code == 422
    assert client.put("/api/supervision/faculty/99999/limit", headers=coord, json={"limit": 2}).status_code == 404
    assert client.put(f"/api/supervision/faculty/{me(client, s1)['id']}/limit", headers=coord, json={"limit": 2}).status_code == 404
    for h in (a, s1):
        assert client.put("/api/supervision/limit", headers=h, json={"limit": 2}).status_code == 403
        assert client.delete("/api/supervision/limit", headers=h).status_code == 403
        assert client.put(f"/api/supervision/faculty/{pid(client, a)}/limit", headers=h, json={"limit": 2}).status_code == 403


def test_accepting_never_goes_past_the_limit(client, db):
    a = fac(client, db, "a")
    s1, s2 = auth(client, db, "s1@x.com"), auth(client, db, "s2@x.com")
    t2 = request(client, db, s2, a).json()["thesis"]["id"]  # waiting for A, who has no limit yet
    form_group(client, db, s1, a)  # A takes a group
    db.add(SupervisionSettings(default_limit=1))  # a limit set behind the app's back: A is full, t2 still asks them
    db.flush()
    res = client.post(f"/api/theses/requests/{t2}/accept", headers=a)
    assert res.status_code == 409 and "limit" in res.json()["detail"]
    assert mine(client, s2)["thesis"]["status"] == "pending"
    assert answer(client, a, t2, False) == 204  # declining still works


def test_the_coordinator_places_queued_groups(client, db):
    coord = auth(client, db, "coord@x.com", Role.coordinator)
    a, b, c = fac(client, db, "a"), fac(client, db, "b"), fac(client, db, "c")
    s, other = auth(client, db, "s@x.com"), auth(client, db, "o@x.com")
    form_group(client, db, other, b)  # B supervises one group
    set_default(client, coord, 1)  # so B is full
    tid = request(client, db, s, a).json()["thesis"]["id"]
    assert allocation(client, coord).json()["queue"] == []  # still with A
    answer(client, a, tid, False)

    data = allocation(client, coord).json()
    assert [q["thesis_id"] for q in data["queue"]] == [tid]
    q = data["queue"][0]
    assert q["group_name"] == "Team" and len(q["members"]) == 3 and [(x["rank"], x["state"]) for x in q["choices"]] == [(1, "declined")]
    assert [e["event"] for e in reversed(data["log"])][-4:] == ["requested", "asked", "declined", "queued"]  # this group's steps
    row_b = next(r for r in data["supervisors"] if r["id"] == pid(client, b))
    assert (row_b["load"], row_b["limit"], row_b["full"]) == (1, 1, True)

    place = lambda h, sup, thesis=tid: client.post(f"/api/supervision/queue/{thesis}/place", headers=h, json={"supervisor_id": sup})
    for h in (s, a):
        assert allocation(client, h).status_code == 403 and place(h, pid(client, c)).status_code == 403
    assert place(coord, pid(client, b)).status_code == 409  # full
    assert place(coord, me(client, other)["id"]).status_code == 422  # not faculty
    assert place(coord, 99999).status_code == 422
    assert place(coord, pid(client, c), thesis=99999).status_code == 404

    res = place(coord, pid(client, c))
    assert res.status_code == 200 and res.json()["queue"] == []
    last = res.json()["log"][0]
    assert (last["event"], last["supervisor"]["id"], last["actor"]["id"]) == ("placed", pid(client, c), pid(client, coord))
    t = mine(client, s)["thesis"]
    assert (t["status"], t["supervisor"]["id"], mine(client, s)["in_queue"], mine(client, s)["can_cancel"]) == ("formed", pid(client, c), False, False)
    assert [x["id"] for x in client.get("/api/theses", headers=c).json()] == [tid]
    assert place(coord, pid(client, c)).status_code == 404  # no longer queued
    assert client.post("/api/theses/mine/register", headers=s).status_code == 200  # a placed group carries on as usual


def test_a_supervisor_sees_their_own_capacity(client, db):
    coord = auth(client, db, "coord@x.com", Role.coordinator)
    a = fac(client, db, "a")
    s = auth(client, db, "s@x.com")
    cap = lambda: client.get("/api/supervision/capacity", headers=a).json()
    assert cap() == {"limit": None, "load": 0, "free": None, "full": False, "asked": 0, "reply_days": REPLY_DAYS}
    set_default(client, coord, 2)
    tid = request(client, db, s, a).json()["thesis"]["id"]
    assert (cap()["asked"], cap()["load"], cap()["free"]) == (1, 0, 2)
    answer(client, a, tid, True)
    assert (cap()["asked"], cap()["load"], cap()["free"], cap()["full"]) == (0, 1, 1, False)
    assert client.get("/api/supervision/capacity", headers=s).status_code == 403
    assert client.get("/api/supervision/capacity", headers=coord).status_code == 403


def test_a_supervisor_leaving_passes_their_groups_on(client, db):
    coord = auth(client, db, "coord@x.com", Role.coordinator)
    a, b = fac(client, db, "a"), fac(client, db, "b")
    s1, s2 = auth(client, db, "s1@x.com"), auth(client, db, "s2@x.com")
    t1 = request(client, db, s1, a, b).json()["thesis"]["id"]  # a second choice exists
    t2 = request(client, db, s2, a).json()["thesis"]["id"]  # a single choice
    assert client.post(f"/api/auth/accounts/{pid(client, a)}/deletion", headers=coord, json=REASON).status_code == 200
    assert run_deletions_due(db) == 1

    assert mine(client, s1)["thesis"]["supervisor"]["id"] == pid(client, b)
    assert states(client, s1) == [(1, "skipped", "unavailable"), (2, "asked", "")]  # the choice stays in the history
    assert mine(client, s1)["choices"][0]["supervisor"] is None  # their account is gone
    assert [r["id"] for r in inbox(client, b)] == [t1]
    state = mine(client, s2)
    assert (state["thesis"]["id"], state["in_queue"]) == (t2, True)  # no one left: the queue, not lost
    assert [q["thesis_id"] for q in allocation(client, coord).json()["queue"]] == [t2]
