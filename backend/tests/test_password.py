"""Changing a password while logged in, and resetting a forgotten one with an emailed code."""
from datetime import timedelta

from app.models.user import MAX_WRONG_CODES, RESEND_AFTER, RESET_LOCKOUT, RESET_WINDOW, Role, User
from tests.conftest import CODE
from tests.helpers import auth, me

NEW = "NewPassword456"


def login(client, id_number, password):
    return client.post("/api/auth/login", data={"username": id_number, "password": password})


def test_change_password_ends_older_sessions_and_keeps_this_one(client, db):
    old = auth(client, db, "c@g.bracu.ac.bd")
    id_number = me(client, old)["id_number"]
    res = client.put("/api/auth/password", headers=old, json={"current_password": "Wrong1234", "new_password": NEW})
    assert (res.status_code, res.json()["detail"]) == (400, "Wrong current password")
    assert client.put("/api/auth/password", headers=old, json={"current_password": "Password123", "new_password": "weak"}).status_code == 422
    res = client.put("/api/auth/password", headers=old, json={"current_password": "Password123", "new_password": "Password123"})
    assert (res.status_code, res.json()["detail"]) == (422, "Choose a new password, not your current one")

    res = client.put("/api/auth/password", headers=old, json={"current_password": "Password123", "new_password": NEW})
    assert res.status_code == 200
    assert client.get("/api/auth/me", headers=old).status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {res.json()['access_token']}"}).status_code == 200
    assert login(client, id_number, "Password123").status_code == 401
    assert login(client, id_number, NEW).status_code == 200


def test_coordinator_password_stays_in_env(client, db):
    coord = auth(client, db, "coord2@bracu.ac.bd", Role.coordinator)
    res = client.put("/api/auth/password", headers=coord, json={"current_password": "Password123", "new_password": NEW})
    assert res.status_code == 403


def test_reset_with_emailed_code(client, db):
    headers = auth(client, db, "r@g.bracu.ac.bd")
    id_number = me(client, headers)["id_number"]
    # Unknown IDs get the same answer, so the endpoint can't reveal which accounts exist.
    assert client.post("/api/auth/password-reset", json={"id_number": "99999999"}).status_code == 204
    assert client.post("/api/auth/password-reset", json={"id_number": "1234"}).status_code == 422  # format only
    assert client.post("/api/auth/password-reset", json={"id_number": id_number}).status_code == 204

    body = {"id_number": id_number, "code": "000000", "new_password": NEW}
    assert client.post("/api/auth/password-reset/confirm", json=body).status_code == 400
    # The current password is refused, and the code still works for a new one.
    same = {**body, "code": CODE, "new_password": "Password123"}
    assert client.post("/api/auth/password-reset/confirm", json=same).status_code == 422
    assert client.post("/api/auth/password-reset/confirm", json={**body, "code": CODE}).status_code == 204
    assert client.get("/api/auth/me", headers=headers).status_code == 401  # old sessions end
    assert login(client, id_number, NEW).status_code == 200
    # One use only.
    assert client.post("/api/auth/password-reset/confirm", json={**body, "code": CODE}).status_code == 400


def test_reset_guesses_are_capped_for_a_day(client, db):
    headers = auth(client, db, "g@g.bracu.ac.bd")
    id_number = me(client, headers)["id_number"]
    user = db.get(User, me(client, headers)["id"])
    client.post("/api/auth/password-reset", json={"id_number": id_number})
    body = {"id_number": id_number, "code": "000000", "new_password": NEW}
    for _ in range(MAX_WRONG_CODES):
        client.post("/api/auth/password-reset/confirm", json=body)
    assert client.post("/api/auth/password-reset/confirm", json={**body, "code": CODE}).status_code == 400

    # A new code within the window gives no fresh guesses.
    user.reset_sent_at -= RESEND_AFTER
    db.commit()
    client.post("/api/auth/password-reset", json={"id_number": id_number})
    assert client.post("/api/auth/password-reset/confirm", json={**body, "code": CODE}).status_code == 400

    # A lapsed code gives no fresh guesses either: they start over a day after the last code, so at most
    # MAX_WRONG_CODES guesses a day.
    user.reset_sent_at -= RESET_WINDOW + timedelta(seconds=1)
    db.commit()
    client.post("/api/auth/password-reset", json={"id_number": id_number})
    assert client.post("/api/auth/password-reset/confirm", json={**body, "code": CODE}).status_code == 400

    # Once the lockout is over, a new code works.
    user.reset_sent_at -= RESET_LOCKOUT
    db.commit()
    client.post("/api/auth/password-reset", json={"id_number": id_number})
    assert client.post("/api/auth/password-reset/confirm", json={**body, "code": CODE}).status_code == 204


def test_a_successful_reset_clears_wrong_guesses(client, db):
    # The owner proved the code, so earlier typos must not shrink their next reset's tries.
    headers = auth(client, db, "t@g.bracu.ac.bd")
    id_number = me(client, headers)["id_number"]
    user = db.get(User, me(client, headers)["id"])
    client.post("/api/auth/password-reset", json={"id_number": id_number})
    body = {"id_number": id_number, "code": "000000", "new_password": NEW}
    for _ in range(MAX_WRONG_CODES - 1):
        client.post("/api/auth/password-reset/confirm", json=body)
    assert client.post("/api/auth/password-reset/confirm", json={**body, "code": CODE}).status_code == 204

    user.reset_sent_at -= RESEND_AFTER  # a new code within the same window
    db.commit()
    client.post("/api/auth/password-reset", json={"id_number": id_number})
    client.post("/api/auth/password-reset/confirm", json=body)  # one typo
    assert client.post("/api/auth/password-reset/confirm", json={**body, "code": CODE, "new_password": "Another789x"}).status_code == 204
