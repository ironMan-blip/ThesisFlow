"""Daily caps that hold across sign-ups and accounts: emailed-code guesses, code emails, login buckets per device
cookie, and the password a deletion request needs."""
from app import rate_limit
from app.config import settings
from app.models.user import User
from tests.helpers import DELETION, auth, me
from tests.test_email_verification import register, verify


def test_wrong_codes_are_capped_per_email_across_sign_ups(client, db, monkeypatch):
    monkeypatch.setattr(rate_limit, "WRONG_CODES_PER_EMAIL_DAY", 2)
    uid = register(client).json()["id"]
    assert [verify(client, code="000000").status_code for _ in range(2)] == [400, 400]
    res = verify(client, code="000000")
    assert res.status_code == 429 and res.headers["Retry-After"]
    # A lapsed sign-up registering again would get fresh tries; the email's daily cap stays.
    assert verify(client).status_code == 429
    assert db.get(User, uid).approved is False


def test_wrong_codes_are_capped_per_ip_across_emails(client, db, monkeypatch):
    monkeypatch.setattr(rate_limit, "WRONG_CODES_PER_IP_DAY", 1)
    register(client)
    assert verify(client, code="000000").status_code == 400
    assert verify(client, code="000000").status_code == 429


def test_a_right_code_is_not_counted(client, db, monkeypatch):
    monkeypatch.setattr(rate_limit, "WRONG_CODES_PER_IP_DAY", 1)
    register(client)
    assert verify(client).status_code == 200
    register(client, email="b@g.bracu.ac.bd", id_number="33333333")
    assert verify(client, code="000000", id_number="33333333").status_code == 400  # the one allowed wrong code


def test_code_emails_to_real_addresses_are_capped_per_ip(client, db, monkeypatch):
    monkeypatch.setattr(rate_limit, "CODE_EMAILS_PER_IP_DAY", 1)
    assert register(client).status_code == 201
    res = register(client, email="b@g.bracu.ac.bd", id_number="33333333")
    assert res.status_code == 429 and db.query(User).filter_by(id_number="33333333").first() is None
    # Fake .test mail goes to Mailpit, not the SMTP quota, so demos and tests never hit it.
    monkeypatch.setattr(settings, "fake_mail_host", "mailpit")  # .test sign-ups need fake mail on
    assert register(client, email="c@g.bracu.test", id_number="44444444").status_code == 201


def test_password_reset_codes_count_toward_the_email_cap(client, db, monkeypatch):
    monkeypatch.setattr(rate_limit, "CODE_EMAILS_PER_IP_DAY", 1)
    headers = auth(client, db, "r@g.bracu.ac.bd")
    assert register(client).status_code == 201  # uses the one code email
    assert client.post("/api/auth/password-reset", json={"id_number": me(client, headers)["id_number"]}).status_code == 204
    assert db.get(User, me(client, headers)["id"]).reset_code_hash is None  # no code sent


def test_a_device_cookie_only_gives_its_own_account_a_login_bucket(client, db, monkeypatch):
    monkeypatch.setitem(rate_limit.LIMITS, "/api/auth/login", 2)
    login = lambda id_number, password="Password123": client.post(
        "/api/auth/login", data={"username": id_number, "password": password}
    ).status_code
    auth(client, db, "other@g.bracu.ac.bd")  # one login on the IP bucket; leaves a device cookie for that account
    owner = me(client, auth(client, db, "owner@g.bracu.ac.bd"))["id_number"]  # its cookie replaces the first
    # The IP bucket is full; the owner's own browser still logs in to the owner's account.
    assert login(owner) == 200
    # The same cookie doesn't buy logins to other accounts: those use the full IP bucket.
    assert login("99999999", "Wrong1234") == 429


def test_a_deletion_request_needs_the_password(client, db):
    student = auth(client, db, "d@g.bracu.ac.bd")
    res = client.post("/api/auth/me/deletion-request", headers=student, json={**DELETION, "current_password": "Wrong1234"})
    assert (res.status_code, res.json()["detail"]) == (400, "Wrong current password")
    assert client.post("/api/auth/me/deletion-request", headers=student, json={"reason": DELETION["reason"]}).status_code == 422
    assert client.post("/api/auth/me/deletion-request", headers=student, json=DELETION).status_code == 200
