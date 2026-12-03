"""Sign-up email verification: a code by email, and only verified sign-ups reach the coordinator. Plus fake mail for
testing: .test addresses only ever reach the mail catcher."""
import smtplib

from sqlalchemy import select

from app.config import settings
from app.models.notification import EmailOutbox
from app.models.user import MAX_WRONG_CODES, RESEND_AFTER, REVIEW_WINDOW, VERIFY_WINDOW, Role, User
from app.services import account_service, auth_service, notification_service
from tests.conftest import CODE
from tests.helpers import auth
from tests.test_notifications import fake_smtp, to

SIGNUP = {"email": "a@g.bracu.ac.bd", "id_number": "22222222", "full_name": "A", "password": "Password123", "role": "student"}
CREDS = {"id_number": "22222222", "password": "Password123"}


def register(client, **changes):
    return client.post("/api/auth/register", json={**SIGNUP, **changes})


def verify(client, code=CODE, **changes):
    return client.post("/api/auth/verify-email", json={**CREDS, "code": code, **changes})


def test_wrong_codes_are_counted_and_end_the_sign_up(client, db):
    uid = register(client).json()["id"]
    # The password is checked first, so only who registered can try codes.
    assert verify(client, password="Wrong1234").status_code == 401
    res = verify(client, code="000000")
    assert (res.status_code, res.json()["detail"]) == (400, f"Wrong code. Use the latest code we emailed you ({MAX_WRONG_CODES - 1} tries left)")
    for _ in range(MAX_WRONG_CODES - 2):
        verify(client, code="000000")
    res = verify(client, code="000000")
    assert res.status_code == 403 and res.json()["detail"].startswith("Too many wrong codes. Register again after")
    # Even the right code is refused now, and the request still holds its email and ID until it lapses.
    assert verify(client).status_code == 403
    assert register(client).status_code == 409
    assert db.get(User, uid).email_verified_at is None


def test_a_new_code_replaces_the_old_one_after_a_wait(client, db, monkeypatch):
    uid = register(client).json()["id"]
    res = client.post("/api/auth/verify-email/resend", json=CREDS)
    assert res.status_code == 429 and res.json()["detail"].startswith("Wait ") and res.headers["Retry-After"]

    db.get(User, uid).verification_sent_at -= RESEND_AFTER
    db.flush()
    monkeypatch.setattr(auth_service, "new_code", lambda: "654321")
    assert client.post("/api/auth/verify-email/resend", json=CREDS).status_code == 204
    assert verify(client).status_code == 400  # the first code no longer works
    res = verify(client, code="654321")
    assert res.status_code == 200 and res.json()["approved"] is False
    assert verify(client, code="654321").status_code == 409  # already verified
    assert client.post("/api/auth/verify-email/resend", json=CREDS).status_code == 409


def test_an_unverified_sign_up_lapses_after_the_verify_window(client, db):
    uid = register(client).json()["id"]
    assert register(client).status_code == 409  # holds its email and ID meanwhile
    db.get(User, uid).created_at -= VERIFY_WINDOW
    db.flush()
    res = client.post("/api/auth/login", data={"username": "22222222", "password": "Password123"})
    assert (res.status_code, res.json()["detail"]) == (403, "You didn't verify your email within 30 minutes. Register again")
    assert verify(client).status_code == 403
    assert register(client).status_code == 201 and db.get(User, uid) is None


def test_lapsed_sign_ups_are_removed_and_verified_ones_told(client, db):
    def signup(n, verified):
        u = auth_service.create_user(db, f"s{n}@g.bracu.ac.bd", f"3333333{n}", "S", "Password123", Role.student, approved=False)
        u.email_verified_at = u.created_at if verified else None
        return u

    live, live_verified, unverified, undecided = signup(1, False), signup(2, True), signup(3, False), signup(4, True)
    unverified.created_at -= VERIFY_WINDOW
    undecided.email_verified_at -= REVIEW_WINDOW
    db.flush()
    assert account_service.purge_lapsed_signups(db) == 2
    left = set(db.scalars(select(User.id_number).where(User.approved.is_(False))))
    assert left == {live.id_number, live_verified.id_number}
    # Only the verified one is emailed: an unverified address may belong to someone who never signed up.
    assert [(r.to_email, r.subject) for r in db.scalars(select(EmailOutbox))] == [
        ("s4@g.bracu.ac.bd", account_service.EXPIRED_SIGNUP)
    ]


def test_a_direct_email_no_server_took_is_dropped(client, db, monkeypatch):
    def reject():
        raise smtplib.SMTPDataError(550, b"5.7.1 message rejected")

    register(client)
    fake_smtp(monkeypatch, send=reject)
    for _ in range(notification_service.MAX_EMAIL_ATTEMPTS):
        notification_service.send_emails(db)
    notification_service.send_emails(db)
    # The code (and the address of someone with no account) is not kept once its tries are used up.
    assert db.scalars(select(EmailOutbox)).all() == []


def test_fake_mail_only_ever_reaches_the_mail_catcher(client, db, monkeypatch):
    # Off: sign-up refuses .test addresses, and their mail goes nowhere, never to the real server.
    assert register(client, email="a@g.bracu.test").status_code == 422
    sent = fake_smtp(monkeypatch)
    auth(client, db, "fake@bracu.test")
    auth(client, db, "real@bracu.ac.bd")
    users = [db.scalar(select(User).where(User.email == e)) for e in ("fake@bracu.test", "real@bracu.ac.bd")]
    notification_service.notify(db, users, "Test alert", "body")
    db.commit()
    notification_service.send_emails(db)
    assert [(to(m), m.via) for m in sent] == [("real@bracu.ac.bd", "smtp.test")]

    # On: sign-up takes them and shows the domain, and their mail goes to the catcher only.
    monkeypatch.setattr(settings, "fake_mail_host", "backup.test")  # fake_smtp's second host stands in for Mailpit
    roles = client.get("/api/auth/signup-options").json()["roles"]
    assert [r["test_email_domain"] for r in roles] == ["g.bracu.test", "bracu.test"]
    assert register(client, email="A@G.Bracu.Test").status_code == 201
    assert register(client, email="f@bracu.test", id_number="44444444", role="faculty", initials="FT").status_code == 201
    assert register(client, email="s@bracu.test", id_number="55555555").status_code == 422  # the faculty one
    sent.clear()
    notification_service.send_emails(db)
    assert sorted((to(m), m.via) for m in sent) == [("a@g.bracu.test", "backup.test"), ("f@bracu.test", "backup.test")]
