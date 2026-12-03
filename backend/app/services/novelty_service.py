"""Novelty alerts (F9): every week the app searches for papers published since the last check, and when one is close to
a thesis group's topic, the group and its supervisor get an alert.

A group's topic is its thesis title and abstract (set by its first proposal upload). Only groups with an accepted thesis
(formed or active) and a proposal are watched, and only papers published after that proposal was first uploaded count:
earlier research is prior art, which is F3's originality check. A group with no topic yet, or whose thesis has ended, is not watched.

How a check runs: for each watched group a few keywords of the topic go to paper_sources (OpenAlex, then arXiv as the
backup); topic_matching scores what comes back; papers at or above ALERT_PERCENT become alerts, at most MAX_ALERTS per group
per check. An alert is never made twice for the same paper. If the outside services are down, the group is skipped, the
run is recorded as partial or failed, and the next one searches the same window again (it also overlaps the last by
OVERLAP, since a service can list a paper days after its publication date).

The check runs as a queued job: the weekly one is queued by work() when it is due, a manual one by request_run (coordinator).
work() is what the background loop calls, once a minute. Who sees an alert: the group's students, its supervisor and a
joined co-supervisor; nobody else, the coordinator included (they see only the runs, never a topic or a paper).
"""

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.novelty import NoveltyAlert, NoveltyRun, RunStatus
from app.models.proposal import Proposal
from app.models.thesis import FORMED, Thesis, ThesisStatus
from app.models.user import Role, User
from app.schemas.novelty import LEVELS, AlertListOut, AlertOut, RunOut, RunsOut
from app.schemas.thesis import PersonOut, ThesisOut
from app.services import notification_service, paper_sources, thesis_service, topic_matching

WEEK = timedelta(days=7)
INTERVAL_DAYS = WEEK // timedelta(days=1)
RETRY_AFTER = timedelta(hours=6)  # after a partial or failed check, try again this much later
STALE_AFTER = timedelta(hours=1)  # a check "running" longer than this was cut off (the server restarted)
OVERLAP = timedelta(days=14)  # each check also re-searches this far back; already-alerted papers are skipped
MAX_LOOKBACK = timedelta(days=60)
CANDIDATES = 25  # papers fetched per group per check
MAX_ALERTS = 5  # alerts per group per check, the closest first
LIST_ROWS = 200
RUN_ROWS = 10
SOURCE_LABELS = {"openalex": "OpenAlex", "arxiv": "arXiv"}

_NO_THESIS = "Form a thesis group first: choose a supervisor on the Thesis page"
_PENDING = "Your supervisor has not accepted your thesis group yet"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def topic_of(thesis: Thesis) -> str | None:
    """The text that stands for a group's topic, or None until its first proposal sets a title. F3 can use it too."""
    return f"{thesis.title}\n{thesis.abstract or ''}" if thesis.title else None


# ---- the check ----------------------------------------------------------------------------------------------


def _monitored(db: Session) -> list[tuple[int, str, str, object]]:
    """(thesis id, title, abstract, the day its topic was first set) for every group that is watched."""
    rows = db.execute(
        select(Thesis.id, Thesis.title, Thesis.abstract, Proposal.created_at)
        .join(Proposal, Proposal.thesis_id == Thesis.id)
        .where(Thesis.status.in_(FORMED), Thesis.title.is_not(None))
        .order_by(Thesis.id)
    )
    return [(tid, title, abstract or "", created.date()) for tid, title, abstract, created in rows]


def _window_start(db: Session, now: datetime):
    last_ok = db.scalar(
        select(NoveltyRun.started_at).where(NoveltyRun.status == RunStatus.ok).order_by(NoveltyRun.started_at.desc()).limit(1)
    )
    return max((last_ok or now) - OVERLAP, now - MAX_LOOKBACK).date()


def _due(db: Session, now: datetime) -> bool:
    last_ok = db.scalar(
        select(NoveltyRun.started_at).where(NoveltyRun.status == RunStatus.ok).order_by(NoveltyRun.started_at.desc()).limit(1)
    )
    done = (RunStatus.ok, RunStatus.partial, RunStatus.failed)
    last_try = db.scalar(
        select(NoveltyRun.started_at).where(NoveltyRun.status.in_(done)).order_by(NoveltyRun.started_at.desc()).limit(1)
    )
    return (last_ok is None or now - last_ok >= WEEK) and (last_try is None or now - last_try >= RETRY_AFTER)


def _fail_stale(db: Session, now: datetime) -> None:
    db.execute(
        update(NoveltyRun)
        .where(NoveltyRun.status == RunStatus.running, NoveltyRun.started_at < now - STALE_AFTER)
        .values(status=RunStatus.failed, finished_at=now, detail="Cut off before it finished (the server restarted)")
    )
    db.commit()


def execute(db: Session, run: NoveltyRun, sources=None, now: datetime | None = None) -> None:
    """Search, score and alert for every watched group. The outside searches happen with no transaction open."""
    started = now or _now()
    run_id = run.id
    since = _window_start(db, started)
    run.status, run.started_at, run.since = RunStatus.running, started, since
    db.commit()
    watched = _monitored(db)
    db.commit()  # end the transaction: the searches below can take minutes

    candidates: dict[int, list[paper_sources.Paper]] = {}
    failures: set[str] = set()
    for thesis_id, title, abstract, topic_day in watched:
        cutoff = max(since, topic_day)
        try:
            papers = paper_sources.search_papers(topic_matching.keywords(title, abstract), since=cutoff, limit=CANDIDATES, sources=sources)
        except paper_sources.SourcesUnavailable as exc:
            failures.add(str(exc))
            continue
        # Only papers published after the group's topic was set, whatever the service returned.
        candidates[thesis_id] = [p for p in papers if p.published_on is not None and p.published_on >= cutoff]

    topics = {tid: f"{title}\n{abstract}" for tid, title, abstract, _ in watched if tid in candidates}
    scores = topic_matching.score_papers(topics, candidates) if candidates else {}
    created = 0
    for thesis_id, papers in candidates.items():
        percent = [round(s * 100) for s in scores[thesis_id]]
        hits = sorted(((p_, p) for p_, p in zip(percent, papers) if p_ >= topic_matching.ALERT_PERCENT), key=lambda h: -h[0])[:MAX_ALERTS]
        found = 0
        try:
            with db.begin_nested():  # a group deleted meanwhile must not stop the rest
                for similarity, p in hits:
                    inserted = db.execute(  # RETURNING only gives back a row that was really added, not a duplicate
                        insert(NoveltyAlert)
                        .values(
                            thesis_id=thesis_id, run_id=run_id, source=p.source, source_id=p.source_id, title=p.title,
                            authors=p.authors, published_on=p.published_on, url=p.url, summary=p.abstract[:800], similarity=similarity,
                        )
                        .on_conflict_do_nothing(constraint="uq_novelty_alerts_paper")
                        .returning(NoveltyAlert.id)
                    ).all()
                    found += len(inserted)
        except IntegrityError:
            continue
        created += found
        if found and (thesis := db.get(Thesis, thesis_id)):
            notification_service.notify(
                db, notification_service.thesis_people(thesis), "New related papers",
                f"{found} new paper{'s' if found > 1 else ''} close to your thesis topic.", "/novelty",
            )

    run = db.get(NoveltyRun, run_id)
    run.theses_checked, run.papers_seen = len(candidates), sum(len(v) for v in candidates.values())
    run.alerts_created, run.failures = created, len(watched) - len(candidates)  # groups that could not be checked
    run.detail = "; ".join(sorted(failures))[:300]
    run.status = RunStatus.ok if not failures else RunStatus.failed if not candidates else RunStatus.partial
    run.finished_at = now or _now()
    db.commit()


def work(db: Session, sources=None, now: datetime | None = None) -> int:
    """The background loop's job, once a minute: run what was asked for, else the weekly check if it is due. Returns runs done."""
    now = now or _now()
    _fail_stale(db, now)
    run = db.scalar(select(NoveltyRun).where(NoveltyRun.status == RunStatus.queued).order_by(NoveltyRun.id).limit(1))
    if run is None and _due(db, now):
        run = NoveltyRun(trigger="weekly", status=RunStatus.queued)
        db.add(run)
        db.flush()
    if run is None:
        return 0
    execute(db, run, sources=sources, now=now)
    return 1


# ---- the coordinator ----------------------------------------------------------------------------------------


def _run_out(r: NoveltyRun) -> RunOut:
    return RunOut(
        id=r.id, trigger=r.trigger, status=r.status, created_at=r.created_at, started_at=r.started_at,
        finished_at=r.finished_at, since=r.since, theses_checked=r.theses_checked, papers_seen=r.papers_seen,
        alerts_created=r.alerts_created, failures=r.failures, detail=r.detail,
        requested_by=r.requested_by and PersonOut.model_validate(r.requested_by),
    )


def _last_ok(db: Session) -> datetime | None:
    return db.scalar(select(NoveltyRun.started_at).where(NoveltyRun.status == RunStatus.ok).order_by(NoveltyRun.started_at.desc()).limit(1))


def runs(db: Session) -> RunsOut:
    rows = list(db.scalars(select(NoveltyRun).order_by(NoveltyRun.id.desc()).limit(RUN_ROWS)))
    last_ok = _last_ok(db)
    return RunsOut(
        runs=[_run_out(r) for r in rows],
        active=any(r.status in (RunStatus.queued, RunStatus.running) for r in rows),
        next_check_after=last_ok + WEEK if last_ok else None,
        threshold=topic_matching.ALERT_PERCENT,
        interval_days=INTERVAL_DAYS,
    )


def request_run(db: Session, user: User) -> RunsOut:
    active = db.scalar(select(NoveltyRun.id).where(NoveltyRun.status.in_((RunStatus.queued, RunStatus.running))).limit(1))
    if active is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A check is already queued or running")
    db.add(NoveltyRun(trigger="manual", status=RunStatus.queued, requested_by_id=user.id))
    db.commit()
    return runs(db)


# ---- groups and supervisors ---------------------------------------------------------------------------------


def _block(thesis: Thesis | None, student: bool) -> str | None:
    if thesis is None:
        return _NO_THESIS
    if thesis.status == ThesisStatus.pending:
        return _PENDING
    if thesis.status not in FORMED:
        return "This thesis has ended, so it is no longer watched"
    if thesis.title is None:
        return (
            "Upload your proposal first: alerts watch your thesis title and abstract"
            if student
            else "This group has not uploaded a proposal yet, so it has no topic to watch"
        )
    return None


def _listing(db: Session, user: User, thesis: Thesis) -> AlertListOut:
    seen = NoveltyAlert.student_seen_at if user.role == Role.student else NoveltyAlert.supervisor_seen_at
    rows = db.execute(
        select(NoveltyAlert, seen.is_(None))
        .where(NoveltyAlert.thesis_id == thesis.id)
        .order_by(NoveltyAlert.created_at.desc(), NoveltyAlert.similarity.desc(), NoveltyAlert.id.desc())
        .limit(LIST_ROWS)
    ).all()
    last = db.scalar(select(func.max(NoveltyRun.finished_at)).where(NoveltyRun.status.in_((RunStatus.ok, RunStatus.partial))))
    last_ok = _last_ok(db)
    block = _block(thesis, user.role == Role.student)
    return AlertListOut(
        thesis=ThesisOut.model_validate(thesis),
        alerts=[
            AlertOut(
                id=a.id, source=a.source, source_label=SOURCE_LABELS.get(a.source, a.source), title=a.title, authors=a.authors,
                published_on=a.published_on, url=a.url, summary=a.summary, similarity=a.similarity,
                level=next(name for name, floor in LEVELS if a.similarity >= floor), created_at=a.created_at, unread=unread,
            )
            for a, unread in rows
        ],
        unread=sum(1 for _, unread in rows if unread),
        monitored=block is None,
        block=block,
        last_checked_at=last,
        next_check_after=last_ok + WEEK if last_ok else None,
        threshold=topic_matching.ALERT_PERCENT,
        interval_days=INTERVAL_DAYS,
    )


def _visible(db: Session, user: User, thesis_id: int) -> Thesis:
    thesis = db.get(Thesis, thesis_id)
    # A pending group has no supervisor yet. The coordinator never sees a thesis.
    if thesis is None or thesis.status == ThesisStatus.pending or not thesis_service.can_view(user, thesis):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No thesis with that id")
    return thesis


def mine(db: Session, user: User) -> AlertListOut:
    thesis = user.thesis
    if thesis is None or thesis.status == ThesisStatus.pending:
        return AlertListOut(
            thesis=None, alerts=[], unread=0, monitored=False, block=_block(thesis, True), last_checked_at=None,
            next_check_after=None, threshold=topic_matching.ALERT_PERCENT, interval_days=INTERVAL_DAYS,
        )
    return _listing(db, user, thesis)


def for_thesis(db: Session, user: User, thesis_id: int) -> AlertListOut:
    return _listing(db, user, _visible(db, user, thesis_id))


def mark_read(db: Session, user: User, thesis: Thesis) -> AlertListOut:
    """Mark every alert of the thesis as read for the caller's side only."""
    column = "student_seen_at" if user.role == Role.student else "supervisor_seen_at"
    db.execute(
        update(NoveltyAlert)
        .where(NoveltyAlert.thesis_id == thesis.id, getattr(NoveltyAlert, column).is_(None))
        .values({column: _now()})
    )
    db.commit()
    return _listing(db, user, thesis)


def mark_read_mine(db: Session, user: User) -> AlertListOut:
    if user.thesis is None or user.thesis.status == ThesisStatus.pending:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "You have no thesis group yet")
    return mark_read(db, user, user.thesis)


def mark_read_thesis(db: Session, user: User, thesis_id: int) -> AlertListOut:
    return mark_read(db, user, _visible(db, user, thesis_id))


def count_unread(db: Session, user: User) -> int:
    """Waiting list in the bell: alerts the caller's side hasn't read. Polled with the bell, so counted in SQL."""
    query = select(func.count(NoveltyAlert.id)).join(Thesis, Thesis.id == NoveltyAlert.thesis_id).where(Thesis.status.in_(FORMED))
    if user.role == Role.student:
        if user.thesis_id is None:
            return 0
        return db.scalar(query.where(Thesis.id == user.thesis_id, NoveltyAlert.student_seen_at.is_(None)))
    joined = (Thesis.co_supervisor_id == user.id) & Thesis.co_supervisor_accepted.is_(True) & Thesis.co_supervisor_approved.is_(True)
    mine_ = or_(Thesis.supervisor_id == user.id, joined)
    return db.scalar(query.where(mine_, NoveltyAlert.supervisor_seen_at.is_(None)))
