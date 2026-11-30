import pytest

from app.models.user import Role
from tests.helpers import auth, supervised_student, upload

pytestmark = pytest.mark.usefixtures("timelines")


def _latest(client, h):
    return client.get("/api/proposals/mine", headers=h).json()["versions"][0]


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

    v = client.get("/api/theses", headers=sup).json()[0]["versions"][0]
    assert (v["review_status"], v["review_note"]) == ("changes_requested", "Add a timeline")
    assert [c["body"] for c in v["threads"][0]["comments"]] == ["Which dataset?", "MNIST"]

    assert client.post(f"/api/proposals/threads/{thread['id']}/resolve", headers=sup).status_code == 204
    assert client.post(f"/api/proposals/threads/{thread['id']}/resolve", headers=h).status_code == 403
    assert client.post(f"/api/proposals/threads/{thread['id']}/comments", headers=h, json={"body": "more"}).status_code == 409

    # A new upload starts pending; the old version keeps its decision and can no longer be reviewed.
    upload(client, h)
    new, old = client.get("/api/proposals/mine", headers=h).json()["versions"][:2]
    assert (new["review_status"], old["review_status"]) == ("pending", "changes_requested")
    assert client.put(f"{url}/review", headers=sup, json={"status": "approved"}).status_code == 409
    assert client.put(f"/api/proposals/versions/{new['id']}/review", headers=sup, json={"status": "approved"}).status_code == 204
    assert _latest(client, h)["review_status"] == "approved"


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
