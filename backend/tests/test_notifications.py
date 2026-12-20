import smtplib
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr

import pytest
from sqlalchemy import delete, select

from app.config import settings
from app.models.milestone import MilestoneTemplate, Phase
from app.models.notification import EmailOutbox, Notification
from app.models.user import Role, User
from app.models.thesis import Thesis
from app.services import notification_service, progress_service
from app.services.progress_service import current_semester_id
from tests import helpers
from tests.conftest import CODE
from tests.helpers import auth, me, upload

pytestmark = pytest.mark.usefixtures("timelines")


def supervised_student(client, db, email):
    """helpers.supervised_student with an empty inbox: the group and supervisor alerts of its setup are cleared."""
    out = helpers.supervised_student(client, db, email)
    db.execute(delete(Notification))
    return out


def fake_smtp(monkeypatch, send=None, connect=None, backup=None):
    """Stand in for the SMTP servers; returns the messages they accept, each marked with .via (the host).
    send/connect are the primary's failures; backup, when given, sets up a backup server with its own {send, connect}."""
    sent = []
    behaviour = {"smtp.test": {"send": send, "connect": connect}, "backup.test": backup or {}}

    class FakeSMTP:
        def __init__(self, host, *a, **kw):
            self.host = host
            fail = behaviour[host].get("connect")
            fail and fail()

        def starttls(self, **kw):
            pass

        def login(self, *a):
            pass

        def send_message(self, msg):
            fail = behaviour[self.host].get("send")
            fail and fail()
            msg.via = self.host
            sent.append(msg)

        def quit(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(settings, "smtp_backup_host", "backup.test" if backup is not None else None)
    monkeypatch.setattr(notification_service.smtplib, "SMTP", FakeSMTP)
    return sent


def to(msg):
    return parseaddr(msg["To"])[1]


def _inbox(client, h):
    return client.get("/api/notifications", headers=h).json()


def _titles(client, h):
    return [n["title"] for n in _inbox(client, h)["items"]]


def test_upload_comment_and_reply_reach_the_other_side(client, db):
    h, sup = supervised_student(client, db, "s@x.com")
    upload(client, h)
    # The uploader isn't told about their own upload; the supervisor and teammates are.
    assert _titles(client, h) == []
    assert _titles(client, sup) == ["New proposal version v1"]

    v = client.get("/api/proposals/mine", headers=h).json()["versions"][0]
    client.post(f"/api/proposals/versions/{v['id']}/threads", headers=sup, json={"section": "methodology", "body": "Which dataset?"})
    assert _titles(client, h) == ["New comment on Methodology (v1)"]
    thread = client.get("/api/proposals/mine", headers=h).json()["versions"][0]["threads"][0]
    client.post(f"/api/proposals/threads/{thread['id']}/comments", headers=h, json={"body": "MNIST"})
    client.put(f"/api/proposals/versions/{v['id']}/review", headers=sup, json={"status": "changes_requested", "note": "Add a timeline"})

    inbox = _inbox(client, h)
    assert inbox["unread"] == 2
    assert (inbox["items"][0]["title"], inbox["items"][0]["link"]) == ("Proposal v1 needs changes", "/review")
    assert _titles(client, sup) == ["New reply on Methodology (v1)", "New proposal version v1"]


def test_read_marks_only_your_own(client, db):
    h, sup = supervised_student(client, db, "s@x.com")
    upload(client, h)
    upload(client, h)
    first, second = _inbox(client, sup)["items"]
    # Someone else's id changes nothing.
    assert client.post(f"/api/notifications/{first['id']}/read", headers=h).status_code == 200
    assert _inbox(client, sup)["unread"] == 2
    # Each read answers with the fresh inbox.
    after = client.post(f"/api/notifications/{first['id']}/read", headers=sup).json()
    assert [(n["id"], n["read"]) for n in after["items"]] == [(first["id"], True), (second["id"], False)]
    assert client.post("/api/notifications/read", headers=sup).json()["unread"] == 0


def test_reminders_go_out_once_3_days_then_1_day_before(client, db):
    h, sup = supervised_student(client, db, "s@x.com")
    due = db.get(MilestoneTemplate, (Phase.P1, current_semester_id(db))).due_at
    notification_service.send_reminders(db, now=due - timedelta(days=4))
    assert _titles(client, h) == []
    notification_service.send_reminders(db, now=due - timedelta(days=2))
    notification_service.send_reminders(db, now=due - timedelta(days=2))
    assert _titles(client, h) == ["P1 is due within 3 days"]
    notification_service.send_reminders(db, now=due - timedelta(hours=5))
    assert _titles(client, h) == ["P1 is due within 1 day", "P1 is due within 3 days"]
    # Students only, and only groups that haven't submitted.
    assert _titles(client, sup) == []
    upload(client, h)
    db.query(Notification).delete()
    notification_service.send_reminders(db, now=due - timedelta(hours=5))
    assert _titles(client, h) == []


def test_batched_thesis_standings_match_one_at_a_time(client, db):
    supervised_student(client, db, "a@x.com")
    h, _ = supervised_student(client, db, "b@x.com")
    upload(client, h)  # one group submitted, one not: both group-milestone branches
    theses = db.scalars(select(Thesis)).all()
    batch = progress_service.thesis_standings(db, theses)
    for t in theses:
        one = progress_service.thesis_standing(db, t)
        assert (batch[t.id].template, batch[t.id].group_milestone, batch[t.id].frozen) == (
            one.template, one.group_milestone, one.frozen
        )


def test_deadline_change_tells_the_groups_held_to_it(client, db):
    h, _ = supervised_student(client, db, "s@x.com")
    coordinator = auth(client, db, "c@x.com", Role.coordinator)
    due_local = (datetime.now(timezone.utc) + timedelta(days=20, hours=6)).strftime("%Y-%m-%dT%H:%M")
    body = {"due_local": due_local, "grace_days": 2, "penalty_per_day": 10, "semester_id": current_semester_id(db)}
    assert client.put("/api/milestones/P1", headers=coordinator, json=body).status_code == 200
    n = _inbox(client, h)["items"][0]
    assert n["title"] == "P1 deadline changed" and "2 grace days at 10% a day" in n["body"]
    # Saving the same values again tells nobody.
    client.put("/api/milestones/P1", headers=coordinator, json=body)
    assert len(_inbox(client, h)["items"]) == 1


def test_emails_follow_the_setting_and_are_sent_once(client, db, monkeypatch):
    h, sup = supervised_student(client, db, "s@x.com")
    assert client.put("/api/notifications/settings", headers=sup, json={"email_notifications": False}).json()["email_notifications"] is False
    upload(client, h)  # the supervisor's alert gets no email
    v = client.get("/api/proposals/mine", headers=h).json()["versions"][0]
    client.post(f"/api/proposals/versions/{v['id']}/threads", headers=sup, json={"section": "general", "body": "Read http://evil.example or bad.example/login or evil。example or 10.0.0.1/login in Section 3.2"})
    sup_id, student_id = me(client, sup)["id"], me(client, h)["id"]
    rows = db.scalars(select(EmailOutbox)).all()
    owners = {o.notification.user_id for o in rows}
    assert student_id in owners and sup_id not in owners

    def fail():
        raise smtplib.SMTPDataError(550, b"message rejected")

    def down():
        calls.append(1)
        raise ConnectionRefusedError("no route")

    fake_smtp(monkeypatch, send=fail)
    notification_service.send_emails(db)
    assert {(r.sent_at, r.attempts) for r in rows} == {(None, 1)} and all("message rejected" in r.last_error for r in rows)

    # Server unreachable: the round stops after one try and no email loses an attempt to the outage.
    calls = []
    fake_smtp(monkeypatch, connect=down)
    notification_service.send_emails(db)
    assert len(calls) == 1 and {r.attempts for r in rows} == {1}

    sent = fake_smtp(monkeypatch)
    notification_service.send_emails(db)
    notification_service.send_emails(db)  # nothing left: each email goes once
    assert len(sent) == len(rows) and all(r.sent_at for r in rows)
    assert ("s@x.com", "New comment on General (v1)") in [(to(m), m["Subject"]) for m in sent]
    # Emails carry the alert's details, but from ThesisFlow's sender a link a user wrote is removed.
    texts = [m.get_body(("plain",)).get_content() for m in sent]
    assert any("Read [link removed, see ThesisFlow] or [link removed, see ThesisFlow] or [link removed, see ThesisFlow] or [link removed, see ThesisFlow] in Section 3.2" in t for t in texts)
    assert not any("evil.example" in m.as_string() or "bad.example" in m.as_string() for m in sent)


def test_supervisor_request_and_meeting_reach_the_other_side(client, db):
    # Other features' events (F8, F16) raise alerts too.
    h, sup = helpers.supervised_student(client, db, "s@x.com")
    assert _titles(client, sup) == ["Supervision request"]
    assert _titles(client, h) == ["Supervisor confirmed"]
    tid = db.get(User, me(client, h)["id"]).thesis_id
    held = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    res = client.post(
        f"/api/meetings/thesis/{tid}", headers=sup,
        json={"held_at": held, "notes": "Kickoff", "student_attended": True, "tasks": []},
    )
    assert res.status_code == 201, res.json()
    assert _titles(client, h)[0] == "Meeting logged"
    assert _titles(client, sup) == ["Supervision request"]  # not told about their own log


def test_account_events_reach_the_user(client, db, monkeypatch):
    # The sign-up code and deletion steps (F1-F3) reach the account owner; a deleted or pending user only by email.
    sent = fake_smtp(monkeypatch)
    coord = auth(client, db, "coord@b.com", Role.coordinator)
    body = {"email": "a@g.bracu.ac.bd", "id_number": "22222222", "full_name": "A", "password": "Password123", "role": "student"}

    verify = {"id_number": "22222222", "password": "Password123", "code": CODE}

    client.post("/api/auth/register", json=body)
    notification_service.send_emails(db)
    assert [(to(m), m["Subject"]) for m in sent] == [("a@g.bracu.ac.bd", f"Your ThesisFlow verification code: {CODE}")]
    assert f"Your ThesisFlow verification code is {CODE}." in sent[0].get_body(("plain",)).get_content()
    assert client.post("/api/auth/verify-email", json=verify).json()["approved"] is True  # no coordinator step
    assert db.scalars(select(EmailOutbox)).all() == []  # sent, so the code isn't kept

    h = auth(client, db, "s@x.com")
    sid = me(client, h)["id"]
    client.post("/api/auth/me/deletion-request", headers=h, json=helpers.DELETION)
    client.delete(f"/api/auth/deletion-requests/{sid}", headers=coord)
    client.post("/api/auth/me/deletion-request", headers=h, json=helpers.DELETION)
    client.post(f"/api/auth/deletion-requests/{sid}/approve", headers=coord)
    client.delete(f"/api/auth/deletion-requests/{sid}", headers=coord)
    assert _titles(client, h) == [
        "Your account deletion was cancelled",
        "Your account deletion was approved",
        "Your account deletion request was rejected",
    ]
    sent.clear()
    notification_service.send_emails(db)
    approved = next(m for m in sent if m["Subject"] == "Your account deletion was approved")
    # Both forms link to the alert's own page in the app.
    text, html = (approved.get_body((kind,)).get_content() for kind in ("plain", "html"))
    assert text.strip().endswith(f"{settings.app_url}/account") and f'href="{settings.app_url}/account"' in html

    # The coordinator's own delete runs at once; the owner gets the reason by email.
    assert client.post(f"/api/auth/accounts/{sid}/deletion", headers=coord, json=helpers.REASON).status_code == 204
    sent.clear()
    notification_service.send_emails(db)
    assert [(to(m), m["Subject"]) for m in sent] == [("s@x.com", "Your ThesisFlow account was deleted")]
    assert helpers.REASON["reason"] in sent[0].get_body(("plain",)).get_content()
    # Each of the user's requests alerts the coordinator in the bell, not only the sidebar badge.
    assert _titles(client, coord) == ["Account deletion request"] * 2


def test_backup_server_takes_over(client, db, monkeypatch):
    # Two students, so each round has two emails: a down primary is tried once, then skipped for the round.
    users = [db.get(User, me(client, auth(client, db, f"s{i}@x.com"))["id"]) for i in range(2)]
    rows = lambda: db.scalars(select(EmailOutbox)).all()

    def notify():
        notification_service.notify(db, users, "Test alert", "body")
        db.commit()

    calls = []

    def down():
        calls.append(1)
        raise ConnectionRefusedError("no route")

    def reject():
        raise smtplib.SMTPDataError(550, b"5.7.1 message rejected")

    def quota():
        calls.append(1)
        raise smtplib.SMTPDataError(550, b"5.4.5 Daily user sending limit exceeded")

    for primary in ({"connect": down}, {"send": reject}, {"send": quota}):
        db.execute(delete(EmailOutbox))
        notify()
        calls.clear()
        sent = fake_smtp(monkeypatch, backup={}, **primary)
        notification_service.send_emails(db)
        assert [m.via for m in sent] == ["backup.test", "backup.test"]
        assert all(r.sent_at and r.attempts == 0 for r in rows())
        assert len(calls) <= 1  # a server that is down is tried once per round, not once per email

    # Both down: nothing sent and no email loses a try.
    db.execute(delete(EmailOutbox))
    notify()
    sent = fake_smtp(monkeypatch, connect=down, backup={"connect": down})
    notification_service.send_emails(db)
    assert sent == [] and {(r.sent_at, r.attempts) for r in rows()} == {(None, 0)}


def test_codes_go_out_before_a_backlog_of_alerts(client, db, monkeypatch):
    # Sign-up and reset codes expire: a flood of alerts queued first must not hold them past their window.
    h, _ = supervised_student(client, db, "s@x.com")
    user = db.get(User, me(client, h)["id"])
    monkeypatch.setattr(notification_service, "EMAIL_BATCH", 3)
    for i in range(3):
        notification_service.notify(db, [user], f"Alert {i}", "body")
    notification_service.email_without_account(db, "new@x.com", "Your code")
    db.commit()
    sent = fake_smtp(monkeypatch)
    notification_service.send_emails(db)
    assert [m["Subject"] for m in sent] == ["Your code", "Alert 0", "Alert 1"]


def test_a_code_email_past_its_end_is_dropped_not_sent_late(client, db, monkeypatch):
    # Servers down until the code expired: sending it then would only fail on the page.
    now = datetime.now(timezone.utc)
    notification_service.email_without_account(db, "old@x.com", "Old code", expires_at=now - timedelta(seconds=1))
    notification_service.email_without_account(db, "new@x.com", "New code", expires_at=now + timedelta(minutes=5))
    db.commit()
    sent = fake_smtp(monkeypatch)
    notification_service.send_emails(db)
    assert [m["Subject"] for m in sent] == ["New code"]
    assert db.scalars(select(EmailOutbox)).all() == []


def test_a_new_code_voids_the_unsent_old_one(client, db, monkeypatch):
    # Servers down while the user asks again: only the code that still works goes out.
    send = notification_service.email_without_account
    send(db, "a@x.com", "Your code: 111111", replaces="Your code")
    send(db, "b@x.com", "Your code: 222222", replaces="Your code")  # another address keeps its own
    send(db, "a@x.com", "Your code: 333333", replaces="Your code")
    db.commit()
    sent = fake_smtp(monkeypatch)
    notification_service.send_emails(db)
    assert sorted(m["Subject"] for m in sent) == ["Your code: 222222", "Your code: 333333"]
