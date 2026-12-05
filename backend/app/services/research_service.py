"""Supervisors' research (F10): the interests a faculty member lists and the papers OpenAlex has under their name,
kept here so a group's topic can be matched against them (recommendation_service) without waiting on the internet.

A supervisor lists up to MAX_INTERESTS interests and pastes their OpenAlex author ID or ORCID iD. Their most recent
MAX_PAPERS papers are then fetched (title, abstract, year, link) and cached, in the background: right after a change, and
again every SYNC_EVERY. If OpenAlex is down the cache stays as it was, the profile says why, and a retry follows after
RETRY_AFTER; with no papers cached a supervisor can still be matched on their listed interests (the "interests only"
fallback). Only a supervisor's own public IDs go out to OpenAlex, never a group's topic.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.models.supervision import FacultyPaper, FacultyProfile
from app.models.user import User
from app.schemas.recommendation import ProfileIn, ProfileOut, ResearchOut, ResearchRowOut, SyncOut
from app.schemas.thesis import PersonOut
from app.services import paper_sources, supervision_service

MAX_PAPERS = 50
SYNC_EVERY = timedelta(days=7)
RETRY_AFTER = timedelta(hours=6)
BATCH = 5  # profiles fetched per round of the background loop, so one round stays short


def _now() -> datetime:
    return datetime.now(timezone.utc)


def tags(profile: FacultyProfile | None) -> list[str]:
    return [t for t in profile.interests.split(",") if t] if profile else []


def _sync_out(profile: FacultyProfile | None, papers: int) -> SyncOut:
    if profile is None:
        return SyncOut(status="none", synced_at=None, papers=0, note="")
    return SyncOut(status=profile.sync_status, synced_at=profile.synced_at, papers=papers, note=profile.sync_note)


def _paper_count(db: Session, user_id: int) -> int:
    return db.scalar(select(func.count(FacultyPaper.id)).where(FacultyPaper.faculty_id == user_id))


def get_profile(db: Session, user: User) -> ProfileOut:
    profile = db.get(FacultyProfile, user.id)
    return ProfileOut(interests=tags(profile), openalex_author=profile and profile.openalex_author, sync=_sync_out(profile, _paper_count(db, user.id)))


def save_profile(db: Session, user: User, data: ProfileIn) -> ProfileOut:
    profile = db.get(FacultyProfile, user.id)
    if profile is None:
        profile = FacultyProfile(user_id=user.id)
        db.add(profile)
    profile.interests = ",".join(data.interests)
    if data.openalex_author != profile.openalex_author:
        # A different person's papers are not this supervisor's: drop them, and fetch the new ones soon.
        db.execute(FacultyPaper.__table__.delete().where(FacultyPaper.faculty_id == user.id))
        profile.openalex_author = data.openalex_author
        profile.synced_at = profile.sync_attempted_at = None
        profile.sync_status, profile.sync_note = ("waiting" if data.openalex_author else "none"), ""
    db.commit()
    return get_profile(db, user)


def sync_one(db: Session, user_id: int, fetch=None, now: datetime | None = None) -> bool:
    """Fetch and cache one supervisor's papers. Returns whether it worked; a failure leaves the cache as it was."""
    now = now or _now()
    fetch = fetch or paper_sources.openalex_author_works
    profile = db.get(FacultyProfile, user_id)
    author = profile.openalex_author if profile else None
    db.commit()  # end the transaction: the fetch below is a slow outside call
    if author is None:
        return False
    try:
        papers = fetch(author, MAX_PAPERS)
        error = None
    except paper_sources.SourceError as exc:
        papers, error = [], f"OpenAlex: {exc}"
    profile = db.get(FacultyProfile, user_id)
    if profile is None or profile.openalex_author != author:  # they changed it meanwhile: that change queued its own sync
        db.commit()
        return False
    profile.sync_attempted_at = now
    if error:
        profile.sync_status, profile.sync_note = "failed", error[:120]
        db.commit()
        return False
    fresh = {p.source_id: p for p in papers}
    cached = {p.source_id: p for p in profile.papers}
    for source_id, row in cached.items():
        if source_id not in fresh:
            db.delete(row)
    for source_id, p in fresh.items():
        row = cached.get(source_id) or FacultyPaper(faculty_id=user_id, source_id=source_id)
        row.title, row.abstract, row.url = p.title, p.abstract[:2000], p.url
        row.year = p.published_on.year if p.published_on else None
        db.add(row)
    profile.synced_at, profile.sync_status, profile.sync_note = now, "ok", ""
    db.commit()
    return True


def work(db: Session, fetch=None, now: datetime | None = None) -> int:
    """The background loop's job, once a minute: fetch the papers of the few supervisors who are due. Returns how many."""
    now = now or _now()
    due = db.scalars(
        select(FacultyProfile.user_id)
        .where(
            FacultyProfile.openalex_author.is_not(None),
            or_(FacultyProfile.synced_at.is_(None), FacultyProfile.synced_at < now - SYNC_EVERY),
            or_(FacultyProfile.sync_attempted_at.is_(None), FacultyProfile.sync_attempted_at < now - RETRY_AFTER),
        )
        .order_by(FacultyProfile.sync_attempted_at.asc().nulls_first(), FacultyProfile.user_id)
        .limit(BATCH)
    ).all()
    db.commit()
    for user_id in due:
        sync_one(db, user_id, fetch=fetch, now=now)
    return len(due)


# ---- the coordinator ----------------------------------------------------------------------------------------


def overview(db: Session) -> ResearchOut:
    profiles = {p.user_id: p for p in db.scalars(select(FacultyProfile))}
    counts = dict(db.execute(select(FacultyPaper.faculty_id, func.count(FacultyPaper.id)).group_by(FacultyPaper.faculty_id)).all())
    rows = []
    for f in supervision_service.available_faculty(db):
        p = profiles.get(f.id)
        rows.append(
            ResearchRowOut(
                **PersonOut.model_validate(f).model_dump(),
                interests=len(tags(p)),
                has_author=bool(p and p.openalex_author),
                sync=_sync_out(p, counts.get(f.id, 0)),
            )
        )
    return ResearchOut(faculty=rows, waiting=sum(1 for r in rows if r.sync.status == "waiting"))


def request_sync(db: Session) -> ResearchOut:
    """Fetch every supervisor's papers again, soon. What is cached stays until the new papers arrive."""
    db.execute(
        update(FacultyProfile)
        .where(FacultyProfile.openalex_author.is_not(None))
        .values(synced_at=None, sync_attempted_at=None, sync_status="waiting", sync_note="")
    )
    db.commit()
    return overview(db)
