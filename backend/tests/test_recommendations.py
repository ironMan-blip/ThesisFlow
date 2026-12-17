from datetime import date, datetime, timedelta, timezone

import pytest

from app.config import settings
from app.models.supervision import FacultyPaper, FacultyProfile
from app.models.user import Role
from app.services import paper_sources, research_service
from app.services.paper_sources import Paper, SourceError
from tests.helpers import DELETION, REASON, auth, form_group, me
from tests.test_paper_sources import RELATED, UNRELATED, reply

TOPIC = "Detecting plant leaf diseases from photographs with convolutional neural networks"
AUTHOR = "A5023888391"


def pid(client, h):
    return me(client, h)["id"]


def paper(ident, item, year=2026, url=None):
    title, abstract = item
    return Paper("openalex", ident, title, "", date(year, 3, 1), url or f"https://doi.org/10.1/{ident}", abstract)


def researcher(client, db, name, papers=(), interests=()):
    """A supervisor with a research profile; their papers are cached as if OpenAlex had answered."""
    h = auth(client, db, f"{name}@x.com", Role.faculty)
    body = {"interests": list(interests), "openalex_author": AUTHOR if papers else None}
    assert client.put("/api/recommendations/profile", headers=h, json=body).status_code == 200
    if papers:
        assert research_service.sync_one(db, pid(client, h), fetch=lambda author, limit: list(papers))
    return h


def suggest(client, h, topic=TOPIC):
    return client.post("/api/recommendations/supervisors", headers=h, json={"topic": topic})


def test_a_topic_gets_supervisors_with_room_whose_research_is_closest(client, db):
    coord = auth(client, db, "coord@x.com", Role.coordinator)
    s = auth(client, db, "s@x.com")
    plant = researcher(client, db, "plant", papers=[paper("W1", RELATED[0]), paper("W2", RELATED[1]), paper("W3", UNRELATED[1])])
    quantum = researcher(client, db, "quantum", papers=[paper("W4", UNRELATED[2])])
    listed = researcher(client, db, "listed", interests=["Plant disease detection", "convolutional neural networks", "rice"])
    full = researcher(client, db, "full", papers=[paper("W5", RELATED[0])])
    leaving = researcher(client, db, "leaving", papers=[paper("W6", RELATED[1])])
    researcher(client, db, "nothing")  # nothing on file: cannot be matched
    client.put(f"/api/supervision/faculty/{pid(client, full)}/limit", headers=coord, json={"limit": 1})
    form_group(client, db, auth(client, db, "taken@x.com"), full)  # now full
    client.put(f"/api/supervision/faculty/{pid(client, plant)}/limit", headers=coord, json={"limit": 3})
    assert client.post("/api/auth/me/deletion-request", headers=leaving, json=DELETION).status_code == 200
    assert client.post(f"/api/auth/deletion-requests/{pid(client, leaving)}/approve", headers=coord).status_code == 200

    res = suggest(client, s)
    assert res.status_code == 200, res.json()
    data = res.json()
    names = [x["supervisor"]["id"] for x in data["suggestions"]]
    assert set(names) == {pid(client, plant), pid(client, listed)}  # not quantum (no match), full, leaving or empty
    assert names == sorted(names, key=lambda i: -next(x["score"] for x in data["suggestions"] if x["supervisor"]["id"] == i))
    assert (data["considered"], data["full"], data["without_research"], data["min_score"]) == (3, 1, 1, 10)

    by = {x["supervisor"]["id"]: x for x in data["suggestions"]}
    a = by[pid(client, plant)]
    assert (a["basis"], a["free_slots"], a["load"], a["interests"]) == ("papers", 3, 0, [])
    assert a["score"] >= 40 and a["level"] in ("strong match", "good match")
    assert a["papers"][0]["title"] == RELATED[0][0] and a["papers"][0]["url"] == "https://doi.org/10.1/W1" and a["papers"][0]["year"] == 2026
    assert [p["similarity"] for p in a["papers"]] == sorted((p["similarity"] for p in a["papers"]), reverse=True)
    assert all(p["title"] != UNRELATED[2][0] for p in a["papers"]) and len(a["papers"]) <= 3

    b = by[pid(client, listed)]
    assert (b["basis"], b["papers"], b["free_slots"]) == ("interests", [], None)  # interests only; no limit set for them
    assert b["interests"] == ["plant disease detection", "convolutional neural networks"]  # the tags that share words
    assert a["supervisor"].keys() == b["supervisor"].keys() and "load" not in a["supervisor"]
    assert client.post("/api/recommendations/supervisors", headers=coord, json={"topic": TOPIC}).status_code == 200


def test_suggestions_work_with_no_research_on_file_and_say_so(client, db):
    s = auth(client, db, "s@x.com")
    assert suggest(client, s).json() == {"suggestions": [], "considered": 0, "full": 0, "without_research": 0, "min_score": 10}
    researcher(client, db, "a")
    researcher(client, db, "b")
    data = suggest(client, s).json()
    assert (data["suggestions"], data["considered"], data["without_research"]) == ([], 0, 2)


def test_a_topic_is_checked_and_only_groups_and_the_coordinator_can_ask(client, db):
    s = auth(client, db, "s@x.com")
    f = auth(client, db, "f@x.com", Role.faculty)
    for topic in ("short", "   too short ", "x" * 1001, "the and of the and of"):  # too short, too long, no meaningful words
        assert suggest(client, s, topic).status_code == 422
    assert client.post("/api/recommendations/supervisors", headers=s, json={}).status_code == 422
    assert suggest(client, f).status_code == 403
    assert client.post("/api/recommendations/supervisors", json={"topic": TOPIC}).status_code == 401


def test_a_supervisor_lists_interests_and_an_openalex_id(client, db):
    f = auth(client, db, "f@x.com", Role.faculty)
    get = lambda: client.get("/api/recommendations/profile", headers=f).json()
    put = lambda **body: client.put("/api/recommendations/profile", headers=f, json=body)
    assert get() == {"interests": [], "openalex_author": None, "sync": {"status": "none", "synced_at": None, "papers": 0, "note": ""}, "max_interests": 10, "max_tag_chars": 40}

    res = put(interests=[" NLP ", "Computer Vision", "nlp", ""], openalex_author="https://openalex.org/authors/a5023888391/")
    assert res.status_code == 200
    assert (res.json()["interests"], res.json()["openalex_author"], res.json()["sync"]["status"]) == (["nlp", "computer vision"], AUTHOR, "waiting")
    assert put(openalex_author="https://orcid.org/0000-0002-1825-009x").json()["openalex_author"] == "0000-0002-1825-009X"
    assert put(openalex_author="  ").json()["openalex_author"] is None and get()["sync"]["status"] == "none"

    for bad in ({"openalex_author": "A12"}, {"openalex_author": "https://example.com/A5023888391"}, {"interests": ["a"] * 11},
                {"interests": ["a,b"]}, {"interests": ["x" * 41]}):
        assert put(**bad).status_code == 422
    student, coord = auth(client, db, "s@x.com"), auth(client, db, "c@x.com", Role.coordinator)
    for h in (student, coord):
        assert client.get("/api/recommendations/profile", headers=h).status_code == 403
        assert client.put("/api/recommendations/profile", headers=h, json={}).status_code == 403


def test_papers_are_fetched_cached_and_kept_when_openalex_is_down(client, db):
    f = auth(client, db, "f@x.com", Role.faculty)
    uid = pid(client, f)
    client.put("/api/recommendations/profile", headers=f, json={"interests": ["rice"], "openalex_author": AUTHOR})
    asked = []

    def fetch(author, limit):
        asked.append((author, limit))
        return [paper("W1", RELATED[0]), paper("W2", RELATED[1])]

    now = datetime.now(timezone.utc)
    assert research_service.work(db, fetch=fetch, now=now) == 1
    assert asked == [(AUTHOR, 50)]  # their ID goes out, and never a topic
    profile = client.get("/api/recommendations/profile", headers=f).json()
    assert (profile["sync"]["status"], profile["sync"]["papers"], profile["sync"]["note"]) == ("ok", 2, "")
    assert research_service.work(db, fetch=fetch, now=now + timedelta(days=6)) == 0  # not due for a week

    def down(author, limit):
        raise SourceError("HTTP 503")

    week = now + timedelta(days=8)
    assert research_service.work(db, fetch=down, now=week) == 1
    profile = client.get("/api/recommendations/profile", headers=f).json()
    assert (profile["sync"]["status"], profile["sync"]["papers"], profile["sync"]["note"]) == ("failed", 2, "OpenAlex: HTTP 503")
    s = auth(client, db, "s@x.com")
    assert [x["supervisor"]["id"] for x in suggest(client, s).json()["suggestions"]] == [uid]  # the cache still answers
    assert research_service.work(db, fetch=fetch, now=week + timedelta(hours=1)) == 0  # too soon to retry

    newer = lambda author, limit: [paper("W2", RELATED[1]), paper("W9", UNRELATED[1], year=2025)]
    assert research_service.work(db, fetch=newer, now=week + timedelta(hours=7)) == 1
    profile = client.get("/api/recommendations/profile", headers=f).json()
    assert (profile["sync"]["status"], profile["sync"]["papers"]) == ("ok", 2)
    assert sorted(p.source_id for p in db.query(FacultyPaper).filter_by(faculty_id=uid)) == ["W2", "W9"]  # W1 gone, W9 new


def test_a_changed_id_drops_the_old_persons_papers_and_a_changed_interest_does_not(client, db):
    f = researcher(client, db, "f", papers=[paper("W1", RELATED[0])], interests=["rice"])
    uid = pid(client, f)
    put = lambda **body: client.put("/api/recommendations/profile", headers=f, json=body).json()
    kept = put(interests=["rice", "wheat"], openalex_author=AUTHOR)
    assert (kept["sync"]["status"], kept["sync"]["papers"]) == ("ok", 1)  # same person: nothing refetched
    other = put(interests=["rice"], openalex_author="A1234567")
    assert (other["sync"]["status"], other["sync"]["papers"]) == ("waiting", 0)  # someone else's papers must not stay
    assert db.query(FacultyPaper).filter_by(faculty_id=uid).count() == 0
    gone = put(interests=["rice"], openalex_author=None)
    assert gone["sync"]["status"] == "none" and db.get(FacultyProfile, uid).synced_at is None


def test_only_a_few_profiles_are_fetched_per_round_and_long_text_is_cut(client, db):
    for i in range(7):
        client.put("/api/recommendations/profile", headers=auth(client, db, f"f{i}@x.com", Role.faculty), json={"openalex_author": AUTHOR})
    long = Paper("openalex", "W1", "A title", "", date(2026, 1, 1), "https://x.org", "word " * 800)
    fetch = lambda author, limit: [long]
    assert research_service.work(db, fetch=fetch) == research_service.BATCH == 5
    assert research_service.work(db, fetch=fetch) == 2  # the rest, the next round
    assert research_service.work(db, fetch=fetch) == 0
    assert max(len(p.abstract) for p in db.query(FacultyPaper)) == 2000


def test_the_coordinator_sees_whose_research_is_on_file_and_can_refresh_it(client, db):
    coord = auth(client, db, "coord@x.com", Role.coordinator)
    s = auth(client, db, "s@x.com")
    a = researcher(client, db, "a", papers=[paper("W1", RELATED[0])], interests=["rice", "wheat"])
    researcher(client, db, "b")
    c = auth(client, db, "c@x.com", Role.faculty)
    client.put("/api/recommendations/profile", headers=c, json={"openalex_author": AUTHOR})

    rows = {r["email"]: r for r in client.get("/api/recommendations/research", headers=coord).json()["faculty"]}
    assert (rows["a@x.com"]["interests"], rows["a@x.com"]["has_author"], rows["a@x.com"]["sync"]["status"], rows["a@x.com"]["sync"]["papers"]) == (2, True, "ok", 1)
    assert (rows["b@x.com"]["has_author"], rows["b@x.com"]["sync"]["status"]) == (False, "none")
    assert rows["c@x.com"]["sync"]["status"] == "waiting"
    assert client.get("/api/recommendations/research", headers=coord).json()["waiting"] == 1

    res = client.post("/api/recommendations/research/sync", headers=coord).json()
    assert res["waiting"] == 2  # a and c will be fetched again
    after = {r["email"]: r for r in res["faculty"]}
    assert (after["a@x.com"]["sync"]["status"], after["a@x.com"]["sync"]["papers"]) == ("waiting", 1)  # the cache stays until new papers arrive
    for h in (s, a):
        assert client.get("/api/recommendations/research", headers=h).status_code == 403
        assert client.post("/api/recommendations/research/sync", headers=h).status_code == 403


@pytest.mark.parametrize("pasted, plain", [
    ("A5023888391", "A5023888391"), ("a5023888391", "A5023888391"), ("  https://openalex.org/A5023888391 ", "A5023888391"),
    ("https://openalex.org/authors/A5023888391/", "A5023888391"), ("openalex.org/A5023888391", "A5023888391"),
    ("0000-0002-1825-0097", "0000-0002-1825-0097"), ("https://orcid.org/0000-0002-1825-009x", "0000-0002-1825-009X"),
    ("", None), ("A12", None), ("W5023888391", None), ("https://evil.example/A5023888391", None), ("A5023888391; drop table", None),
    ("0000-0002-1825-009", None), ("https://openalex.org/works/W123456789", None),
])
def test_what_a_person_pastes_becomes_a_plain_id_or_is_refused(pasted, plain):
    assert paper_sources.author_key(pasted) == plain


def test_an_authors_papers_are_asked_for_by_id_or_orcid(monkeypatch):
    sent = []
    monkeypatch.setattr(settings, "openalex_mailto", None)
    reply(monkeypatch, payload={"results": [{"id": "https://openalex.org/W1", "title": "A paper", "publication_date": "2026-02-02"}]}, record=sent)
    papers = paper_sources.openalex_author_works("https://openalex.org/A5023888391", 50)
    assert [p.title for p in papers] == ["A paper"]
    params = sent[0][1]
    assert (params["filter"], params["sort"], params["per-page"]) == ("author.id:A5023888391", "publication_date:desc", 50)
    assert "abstract_inverted_index" in params["select"] and "search" not in params
    paper_sources.openalex_author_works("0000-0002-1825-0097", 10)
    assert sent[1][1]["filter"] == "author.orcid:0000-0002-1825-0097"
    with pytest.raises(SourceError):
        paper_sources.openalex_author_works("not an id", 10)
    assert len(sent) == 2  # a bad ID never reaches OpenAlex
