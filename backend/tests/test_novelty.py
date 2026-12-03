from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models.novelty import NoveltyAlert, NoveltyRun, RunStatus
from app.models.thesis import Thesis, ThesisStatus
from app.models.user import Role
from app.services import novelty_service, paper_sources
from app.services.paper_sources import Paper, SourceError
from tests.helpers import PDF, ask_supervisor, auth, me
from tests.test_paper_sources import RELATED, TOPIC, UNRELATED

pytestmark = pytest.mark.usefixtures("timelines")  # a proposal upload needs the phase timeline

TITLE, ABSTRACT = TOPIC.split("\n", 1)
QUANTUM = ("Quantum error correction decoders for surface codes", "We design fast decoders for surface codes on superconducting qubits with realistic noise.")


def group(client, db, n=0, co=False, title=TITLE, abstract=ABSTRACT, propose=True):
    """An active thesis group with a proposal (its topic). Returns (student, supervisor, co-supervisor or None, thesis id)."""
    s = auth(client, db, f"s{n}@x.com")
    sup = auth(client, db, f"sup{n}@x.com", Role.faculty)
    tid = ask_supervisor(client, db, s, sup).json()["thesis"]["id"]
    assert client.post(f"/api/theses/requests/{tid}/accept", headers=sup).status_code == 204
    co_h = auth(client, db, f"co{n}@x.com", Role.faculty) if co else None
    if co:
        assert client.post("/api/theses/mine/co-supervisor", headers=s, json={"co_supervisor_id": me(client, co_h)["id"]}).status_code == 200
        for h in (co_h, sup):
            assert client.post(f"/api/theses/requests/{tid}/accept", headers=h).status_code == 204
    assert client.post("/api/theses/mine/register", headers=s).status_code == 200
    if propose:
        res = client.post("/api/proposals/mine/versions", headers=s, data={"title": title, "abstract": abstract}, files={"file": ("p.pdf", PDF, "application/pdf")})
        assert res.status_code == 201, res.json()
    return s, sup, co_h, tid


def paper(ident, item, days_ago=0, url="https://journal.example/p", source="openalex"):
    title, abstract = item
    return Paper(source, ident, title, "Ana Roy, Ben Das", date.today() - timedelta(days=days_ago), url, abstract)


def source(papers, queries=None):
    def answer(query, since, limit):
        if queries is not None:
            queries.append((query, since))
        return list(papers)

    return answer


def down(query, since, limit):
    raise SourceError("HTTP 503")


def alerts(client, h):
    return client.get("/api/novelty/mine", headers=h).json()


def coord(client, db):
    return auth(client, db, "coord@x.com", Role.coordinator)


def test_a_check_alerts_only_on_close_papers_published_after_the_topic_was_set(client, db):
    s, sup, _, tid = group(client, db)
    old = paper("W3", RELATED[1], days_ago=5)  # published before the proposal: prior art, F3's job
    undated = Paper("openalex", "W4", RELATED[2][0], "", None, "", "")
    papers = [paper("W1", RELATED[0], url="https://doi.org/10.1/w1"), paper("W2", UNRELATED[2]), old, undated]
    assert novelty_service.work(db, sources=(source(papers),)) == 1

    data = alerts(client, s)
    assert [a["source_id"] if "source_id" in a else a["title"] for a in data["alerts"]] == [RELATED[0][0]]
    a = data["alerts"][0]
    assert (a["source_label"], a["url"], a["authors"], a["unread"]) == ("OpenAlex", "https://doi.org/10.1/w1", "Ana Roy, Ben Das", True)
    assert a["similarity"] >= 60 and a["level"] == "very close"
    assert (data["monitored"], data["block"], data["unread"], data["thesis"]["id"]) == (True, None, 1, tid)
    assert data["last_checked_at"] and data["threshold"] == 30 and data["interval_days"] == 7
    run = db.scalar(select(NoveltyRun))
    assert (run.trigger, run.status, run.theses_checked, run.papers_seen, run.alerts_created, run.failures) == ("weekly", RunStatus.ok, 1, 2, 1, 0)


def test_the_same_paper_is_never_alerted_twice_and_each_check_is_capped(client, db):
    s, sup, _, tid = group(client, db)
    same = [paper("W1", RELATED[0])]
    novelty_service.work(db, sources=(source(same),))
    assert len(alerts(client, s)["alerts"]) == 1
    assert novelty_service.work(db, sources=(source(same),)) == 0  # not due again for a week

    c = coord(client, db)
    assert client.post("/api/novelty/runs", headers=c).status_code == 202
    novelty_service.work(db, sources=(source(same),))  # the coordinator asked: searches the same window again
    manual = db.scalars(select(NoveltyRun).order_by(NoveltyRun.id)).all()[-1]
    assert (manual.trigger, manual.alerts_created, manual.papers_seen) == ("manual", 0, 1)
    assert len(alerts(client, s)["alerts"]) == 1

    many = [paper(f"X{i}", (f"Leaf disease detection with convolutional neural networks part {i}", RELATED[0][1])) for i in range(8)]
    client.post("/api/novelty/runs", headers=c)
    novelty_service.work(db, sources=(source(many),))
    assert len(alerts(client, s)["alerts"]) == 1 + novelty_service.MAX_ALERTS  # the closest few, not a flood


def test_outside_services_being_down_never_breaks_a_check_and_the_next_one_catches_up(client, db):
    s, sup, _, tid = group(client, db)
    good = (source([paper("W1", RELATED[0])]),)

    def also_down(query, since, limit):
        raise SourceError("HTTP 429")

    assert novelty_service.work(db, sources=(down, also_down)) == 1
    run = db.scalar(select(NoveltyRun))
    assert (run.status, run.theses_checked, run.failures, run.alerts_created) == (RunStatus.failed, 0, 1, 0)
    assert run.detail == "down: HTTP 503; also_down: HTTP 429"
    assert alerts(client, s)["alerts"] == [] and novelty_service.work(db, sources=good) == 0  # too soon to retry

    later = datetime.now(timezone.utc) + timedelta(hours=7)
    assert novelty_service.work(db, sources=good, now=later) == 1  # after the retry delay, with the same window
    assert [r.status for r in db.scalars(select(NoveltyRun).order_by(NoveltyRun.id))] == [RunStatus.failed, RunStatus.ok]
    assert len(alerts(client, s)["alerts"]) == 1

    s2, _, _, _ = group(client, db, n=1, title=QUANTUM[0], abstract=QUANTUM[1])
    picky = lambda query, since, limit: (_ for _ in ()).throw(SourceError("HTTP 500")) if "quantum" in query else [paper("W2", RELATED[1])]
    client.post("/api/novelty/runs", headers=coord(client, db))
    novelty_service.work(db, sources=(picky,))
    partial = db.scalars(select(NoveltyRun).order_by(NoveltyRun.id)).all()[-1]
    assert (partial.status, partial.theses_checked, partial.failures) == (RunStatus.partial, 1, 1)
    assert partial.alerts_created == 1  # the group that could be checked still got its alert


def test_only_groups_with_an_accepted_thesis_and_a_topic_are_watched(client, db):
    group(client, db, n=0)  # watched
    no_topic, _, _, _ = group(client, db, n=1, propose=False)  # no proposal yet: no topic
    pending = auth(client, db, "p@x.com")
    ask_supervisor(client, db, pending, auth(client, db, "psup@x.com", Role.faculty))  # not accepted yet
    _, _, _, ended = group(client, db, n=2)
    _, _, _, dropped = group(client, db, n=3)
    db.get(Thesis, ended).status = ThesisStatus.completed
    db.get(Thesis, dropped).status = ThesisStatus.dropped
    db.flush()

    queries = []
    novelty_service.work(db, sources=(source([], queries),))
    assert len(queries) == 1 and queries[0][0] == "plant disease detection leaf images convolutional neural networks"
    run = db.scalar(select(NoveltyRun))
    assert (run.status, run.theses_checked) == (RunStatus.ok, 1)
    assert novelty_service.topic_of(db.get(Thesis, ended)) == TOPIC  # F3 can reuse the topic text
    assert alerts(client, auth(client, db, "x@x.com"))["block"].startswith("Form a thesis group")
    assert "Upload your proposal" in alerts(client, no_topic)["block"]
    assert alerts(client, pending)["block"] == novelty_service._PENDING


def test_who_sees_an_alert_and_each_side_reads_it_separately(client, db):
    s, sup, co, tid = group(client, db, co=True)
    novelty_service.work(db, sources=(source([paper("W1", RELATED[0])]),))
    other_student = auth(client, db, "o@x.com")
    other_faculty = auth(client, db, "of@x.com", Role.faculty)
    c = coord(client, db)

    for h in (s, sup, co):
        shown = client.get(f"/api/novelty/thesis/{tid}", headers=h) if h is not s else client.get("/api/novelty/mine", headers=s)
        assert shown.status_code == 200 and len(shown.json()["alerts"]) == 1 and shown.json()["alerts"][0]["unread"] is True
    for h in (other_student, other_faculty, c):
        assert client.get(f"/api/novelty/thesis/{tid}", headers=h).status_code == 404  # the coordinator never sees a topic
        assert client.post(f"/api/novelty/thesis/{tid}/read", headers=h).status_code == 404
    for h in (sup, c):
        assert client.get("/api/novelty/mine", headers=h).status_code == 403
        assert client.post("/api/novelty/mine/read", headers=h).status_code == 403

    # The bell tells the group and its supervisors, and nobody else.
    alerted = lambda h: "New related papers" in [n["title"] for n in client.get("/api/notifications", headers=h).json()["items"]]
    assert [alerted(h) for h in (s, sup, co, other_student, other_faculty, c)] == [True, True, True, False, False, False]
    waiting = lambda h: client.get("/api/notifications", headers=h).json()["waiting"]
    assert client.post("/api/notifications/read", headers=sup).status_code == 204
    assert waiting(sup) == {"novelty": 1}  # reading the bell alert doesn't hide the unread papers
    assert waiting(s) == {"novelty": 1} and waiting(other_student) == {} and waiting(c) == {}

    assert client.post("/api/novelty/mine/read", headers=s).json()["unread"] == 0
    assert waiting(s) == {} and waiting(sup) == {"novelty": 1}  # each side reads its own
    assert client.get(f"/api/novelty/thesis/{tid}", headers=sup).json()["unread"] == 1
    assert client.post(f"/api/novelty/thesis/{tid}/read", headers=sup).json()["unread"] == 0
    assert client.get(f"/api/novelty/thesis/{tid}", headers=co).json()["unread"] == 0  # supervisor and co-supervisor share one side
    assert client.get("/api/novelty/mine", headers=s).json()["alerts"][0]["unread"] is False


def test_the_coordinator_runs_and_sees_checks_but_never_a_paper(client, db):
    s, sup, _, tid = group(client, db)
    c = coord(client, db)
    assert client.get("/api/novelty/runs", headers=c).json() == {
        "runs": [], "active": False, "next_check_after": None, "threshold": 30, "interval_days": 7,
    }
    res = client.post("/api/novelty/runs", headers=c)
    assert res.status_code == 202 and res.json()["active"] is True
    assert res.json()["runs"][0]["status"] == "queued" and res.json()["runs"][0]["requested_by"]["id"] == me(client, c)["id"]
    assert client.post("/api/novelty/runs", headers=c).status_code == 409  # one at a time

    assert novelty_service.work(db, sources=(source([paper("W1", RELATED[0])]),)) == 1
    data = client.get("/api/novelty/runs", headers=c).json()
    run = data["runs"][0]
    assert (data["active"], run["status"], run["trigger"], run["alerts_created"], run["theses_checked"]) == (False, "ok", "manual", 1, 1)
    assert data["next_check_after"] is not None and "alerts" not in data and "title" not in str(run)

    for h in (s, sup):
        assert client.get("/api/novelty/runs", headers=h).status_code == 403
        assert client.post("/api/novelty/runs", headers=h).status_code == 403


def test_the_weekly_check_runs_when_due_and_a_cut_off_check_is_closed(client, db):
    group(client, db)
    now = datetime.now(timezone.utc)
    src = (source([]),)
    assert novelty_service.work(db, sources=src, now=now) == 1  # the first one is due at once
    assert novelty_service.work(db, sources=src, now=now + timedelta(days=6)) == 0
    assert novelty_service.work(db, sources=src, now=now + timedelta(days=8)) == 1
    assert [r.trigger for r in db.scalars(select(NoveltyRun).order_by(NoveltyRun.id))] == ["weekly", "weekly"]

    cut = NoveltyRun(trigger="weekly", status=RunStatus.running, started_at=now + timedelta(days=8) - timedelta(hours=2))
    db.add(cut)
    db.flush()
    novelty_service.work(db, sources=src, now=now + timedelta(days=8, minutes=1))
    db.refresh(cut)
    assert cut.status == RunStatus.failed and "Cut off" in cut.detail  # the server restarted mid-check
