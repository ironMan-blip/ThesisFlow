import pytest

from app.models.user import Role
from tests.helpers import auth, supervised_student, upload

pytestmark = pytest.mark.usefixtures("timelines")


def _latest(client, h):
    return client.get("/api/proposals/mine", headers=h).json()["versions"][0]


def _board(client, h):
    """The review page's latest version as the viewer h sees it."""
    return client.get("/api/proposals/review", headers=h).json()["theses"][0]["versions"][0]


def _flags(v):
    return v["can_comment"], v["can_decide"], [(t["can_reply"], t["can_resolve"]) for t in v["threads"]]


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
    assert client.post(f"/api/proposals/threads/{thread['id']}/resolve", headers=sup).status_code == 409
    assert client.post(f"/api/proposals/threads/{thread['id']}/resolve", headers=h).status_code == 403
    assert client.post(f"/api/proposals/threads/{thread['id']}/comments", headers=h, json={"body": "more"}).status_code == 409

    # A new upload starts pending; the old version keeps its decision and can no longer be reviewed.
    upload(client, h)
    new, old = client.get("/api/proposals/mine", headers=h).json()["versions"][:2]
    assert (new["review_status"], old["review_status"]) == ("pending", "changes_requested")
    assert client.put(f"{url}/review", headers=sup, json={"status": "approved"}).status_code == 409
    assert client.put(f"/api/proposals/versions/{new['id']}/review", headers=sup, json={"status": "approved"}).status_code == 204
    assert (_latest(client, h)["review_status"], _latest(client, h)["review_status_label"]) == ("approved", "Approved")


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
    assert client.post(f"/api/proposals/threads/{tid}/comments", headers=h, json={"body": "still here"}).status_code == 404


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
    assert _flags(_board(client, h)) == (False, False, [(False, False)])
    assert _flags(_board(client, sup)) == (False, False, [(False, False)])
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
    client.post(f"/api/proposals/versions/{v['id']}/threads", headers=sup, json={"section": "general", "body": "hi"})
    tid = _latest(client, h)["threads"][0]["id"]
    thesis = _thesis(client, db, h)
    thesis.phase, thesis.phase_started_at = Phase.P2, datetime.now(timezone.utc)  # what the rollover does
    db.flush()
    # Open comments still take replies, but the old phase's version takes no new comment or decision.
    assert _flags(_board(client, h)) == (False, False, [(True, False)])
    assert _flags(_board(client, sup)) == (False, False, [(True, True)])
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


def test_review_board_flags_what_each_viewer_may_do(client, db):
    h, sup = supervised_student(client, db, "board@x.com")
    assert client.get("/api/proposals/review", headers=h).json()["theses"] == []  # nothing uploaded yet
    upload(client, h)
    v = _latest(client, h)
    client.post(f"/api/proposals/versions/{v['id']}/threads", headers=sup, json={"section": "methodology", "body": "hi"})

    page = client.get("/api/proposals/review", headers=sup).json()
    assert page["reviewer"] is True
    assert [c["value"] for c in page["decisions"]] == ["approved", "changes_requested", "rejected"]
    assert page["theses"][0]["versions"][0]["threads"][0]["section_label"] == "Methodology"
    assert _flags(_board(client, sup)) == (True, True, [(True, True)])
    assert client.get("/api/proposals/review", headers=h).json()["reviewer"] is False
    assert _flags(_board(client, h)) == (False, False, [(True, False)])

    # The co-supervisor comments and resolves but doesn't decide.
    from tests.helpers import me

    co = auth(client, db, "co@x.com", Role.faculty)
    thesis = _thesis(client, db, h)
    thesis.co_supervisor_id = me(client, co)["id"]
    thesis.co_supervisor_accepted = thesis.co_supervisor_approved = True
    db.flush()
    assert _flags(_board(client, co)) == (True, False, [(True, True)])

    # Once decided, the version takes comments but no second decision.
    client.put(f"/api/proposals/versions/{v['id']}/review", headers=sup, json={"status": "approved"})
    assert _flags(_board(client, sup)) == (True, False, [(True, True)])


def test_version_list_query_count_does_not_grow_with_versions(client, db):
    # Threads, comments and authors load per level (lazy="selectin"), not once per version.
    from sqlalchemy import event

    h, sup = supervised_student(client, db, "nplus1@g.bracu.ac.bd")

    def queries():
        db.expire_all()
        n = [0]
        engine = db.get_bind().engine
        bump = lambda *a: n.__setitem__(0, n[0] + 1)
        event.listen(engine, "before_cursor_execute", bump)
        try:
            for url in ("/api/proposals/mine", "/api/proposals/review"):
                assert client.get(url, headers=h).status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", bump)
        return n[0]

    def add_version():
        upload(client, h)
        vid = _latest(client, h)["id"]
        assert client.post(f"/api/proposals/versions/{vid}/threads", json={"section": "general", "body": "x"}, headers=sup).status_code == 204

    add_version()
    one = queries()
    for _ in range(3):
        add_version()
    assert queries() == one


def test_comments_and_replies_are_rate_limited_per_user(client, db, monkeypatch):
    # Each comment emails everyone on the thesis, so a flood would use up the mail quota sign-up codes need.
    from app import rate_limit

    monkeypatch.setattr(rate_limit, "COMMENTS_PER_USER", 2)
    h, sup = supervised_student(client, db, "s@x.com")
    upload(client, h)
    url = f"/api/proposals/versions/{_latest(client, h)['id']}/threads"
    assert client.post(url, headers=sup, json={"section": "general", "body": "One"}).status_code == 204
    thread = _latest(client, h)["threads"][0]
    replies = f"/api/proposals/threads/{thread['id']}/comments"
    assert client.post(replies, headers=sup, json={"body": "Two"}).status_code == 204
    r = client.post(replies, headers=sup, json={"body": "Three"})  # threads and replies share one budget
    assert r.status_code == 429 and "Retry-After" in r.headers
    assert client.post(url, headers=sup, json={"section": "general", "body": "Four"}).status_code == 429
    assert client.post(replies, headers=h, json={"body": "The student has their own"}).status_code == 204


def test_comments_have_a_daily_cap_too(client, db, monkeypatch):
    # The minute limit alone lets one user use up the day's email quota in minutes.
    from app import rate_limit

    monkeypatch.setattr(rate_limit, "COMMENTS_PER_USER_DAY", 2)
    h, sup = supervised_student(client, db, "s@x.com")
    upload(client, h)
    url = f"/api/proposals/versions/{_latest(client, h)['id']}/threads"
    for body in ("One", "Two"):
        assert client.post(url, headers=sup, json={"section": "general", "body": body}).status_code == 204
    r = client.post(url, headers=sup, json={"section": "general", "body": "Three"})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 60  # waits for the day window, not the minute


def test_a_pasted_no_break_space_in_a_comment_is_a_space(client, db):
    h, sup = supervised_student(client, db, "s@x.com")
    upload(client, h)
    v = _latest(client, h)
    res = client.post(f"/api/proposals/versions/{v['id']}/threads", headers=sup, json={"section": "general", "body": "Use\u00a0MNIST"})
    assert res.status_code == 204
    assert _latest(client, h)["threads"][0]["comments"][0]["body"] == "Use MNIST"
