"""Weekly work log (F17): each thesis member logs the hours and work of every week; quiet members are flagged.

Who can do what: each group member adds, edits and deletes their own entries, only while the thesis is
active. The thesis's supervisor and joined co-supervisor can read. Everyone else (the coordinator included: they never
see individual theses) gets 404, as if the thesis did not exist. Every change takes the thesis row lock first, so a double click can't log a week twice.

Weeks run Saturday to Friday in Dhaka time. One entry per member per week; editing replaces it.

Quiet rule: a member is quiet when at least QUIET_WEEKS whole weeks have passed since their last logged week
(or since the group was formed, if they never logged) with nothing logged. The running week never counts.
"""

from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.orm import Session, selectinload

from app.models.thesis import Thesis, ThesisStatus
from app.models.user import Role, User
from app.models.work_log import WorkLog
from app.schemas.thesis import PersonOut, ThesisOut
from app.schemas.work_log import (
    QUIET_WEEKS,
    MemberOut,
    QuietOut,
    WorkLogIn,
    WorkLogListOut,
    WorkLogOut,
    WorkLogUpdate,
)
from app.services import thesis_service

# Bangladesh has no daylight saving, so a fixed offset is enough (and needs no tz database in the container).
DHAKA = timezone(timedelta(hours=6))
WEEK_STARTS_ON = 5  # Saturday; date.weekday() counts Monday as 0
MAX_MISSING_WEEKS = 26  # the form never offers more than half a year of past weeks

_READ_ONLY = {
    ThesisStatus.completed: "This thesis is completed, so its work log is read-only",
    ThesisStatus.dropped: "This thesis is archived, so its work log is read-only",
}


def today() -> date:
    """Today in Dhaka. A function so tests can move the clock."""
    return datetime.now(DHAKA).date()


def week_start(day: date) -> date:
    return day - timedelta(days=(day.weekday() - WEEK_STARTS_ON) % 7)


def members(thesis: Thesis) -> list[User]:
    """The students who log work for this thesis: its current group members."""
    return list(thesis.members)


def _missing(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"No {what} with that id")


def _first_week(thesis: Thesis) -> date:
    # The week the group was formed: nobody can log weeks before it.
    return week_start(thesis.created_at.astimezone(DHAKA).date())


def _weeks_between(first: date, last: date) -> int:
    return (last - first).days // 7


def _plural(n: int) -> str:
    return f"{n} week" if n == 1 else f"{n} weeks"


def _quiet_state(thesis: Thesis, last_logged: date | None, now_week: date) -> tuple[int, bool, str | None]:
    """(whole weeks missed, quiet?, note) for one member. Only active theses can have quiet members."""
    base = last_logged or _first_week(thesis)
    missed = max(0, _weeks_between(base, now_week) - 1)
    quiet = thesis.status == ThesisStatus.active and missed >= QUIET_WEEKS
    return missed, quiet, (f"No work logged for {_plural(missed)}" if quiet else None)


def _visible(db: Session, user: User, thesis_id: int) -> Thesis:
    thesis = db.get(Thesis, thesis_id)
    # A pending group has no supervisor yet, so it has no work log.
    if thesis is None or thesis.status == ThesisStatus.pending or not thesis_service.can_view(user, thesis):
        raise _missing("thesis")
    return thesis


def _missing_weeks(thesis: Thesis, logged: set[date]) -> list[date]:
    weeks, cur, first = [], week_start(today()), _first_week(thesis)
    while cur >= first and len(weeks) < MAX_MISSING_WEEKS:
        if cur not in logged:
            weeks.append(cur)
        cur -= timedelta(days=7)
    return weeks


def _listing(db: Session, user: User, thesis: Thesis) -> WorkLogListOut:
    rows = list(
        db.scalars(
            select(WorkLog)
            .where(WorkLog.thesis_id == thesis.id)
            .order_by(WorkLog.week_start.desc(), WorkLog.id.desc())
            .options(selectinload(WorkLog.student))
        )
    )
    active = thesis.status == ThesisStatus.active
    now_week = week_start(today())

    summaries = []
    for member in members(thesis):
        mine = [r for r in rows if r.student_id == member.id]
        last = max((r.week_start for r in mine), default=None)
        missed, quiet, note = _quiet_state(thesis, last, now_week)
        summaries.append(
            MemberOut(
                student=PersonOut.model_validate(member),
                total_hours=sum(r.hours for r in mine),
                weeks_logged=len(mine),
                last_logged_week=last,
                missed_weeks=missed,
                quiet=quiet,
                quiet_note=note,
            )
        )

    logs = []
    for r in rows:
        out = WorkLogOut.model_validate(r)
        out.can_edit = user.role == Role.student and active and r.student_id == user.id
        logs.append(out)

    missing: list[date] = []
    can_log, block = False, None
    if user.role == Role.student:
        missing = _missing_weeks(thesis, {r.week_start for r in rows if r.student_id == user.id})
        if not active:
            block = _READ_ONLY.get(thesis.status)
        elif not missing:
            block = "You have logged every week so far"
        can_log = active and bool(missing)

    return WorkLogListOut(
        thesis=ThesisOut.model_validate(thesis),
        members=summaries,
        logs=logs,
        can_log=can_log,
        log_block=block,
        missing_weeks=missing,
        current_week_start=now_week,
    )


def mine(db: Session, user: User) -> WorkLogListOut:
    thesis = user.thesis
    if thesis is None or thesis.status == ThesisStatus.pending:
        return WorkLogListOut(
            thesis=None,
            members=[],
            logs=[],
            can_log=False,
            log_block="You can log work once your supervisor accepts your thesis group",
        )
    return _listing(db, user, thesis)


def for_thesis(db: Session, user: User, thesis_id: int) -> WorkLogListOut:
    return _listing(db, user, _visible(db, user, thesis_id))


def _lock_thesis(db: Session, user: User, thesis_id: int | None, what: str) -> Thesis:
    """The student's own thesis, row-locked, for a member who may change its work log right now."""
    thesis = db.scalar(select(Thesis).where(Thesis.id == thesis_id).with_for_update()) if thesis_id else None
    if thesis is None or thesis.status == ThesisStatus.pending or user.id not in {m.id for m in members(thesis)}:
        raise _missing(what)
    if thesis.status != ThesisStatus.active:
        raise HTTPException(status.HTTP_409_CONFLICT, _READ_ONLY[thesis.status])
    return thesis


def _out(entry: WorkLog) -> WorkLogOut:
    out = WorkLogOut.model_validate(entry)
    out.can_edit = True  # only the owner of an active thesis reaches here
    return out


def create(db: Session, user: User, data: WorkLogIn) -> WorkLogOut:
    thesis = _lock_thesis(db, user, user.thesis_id, "thesis group")
    week = week_start(data.week_of)
    if week > week_start(today()):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "week_of: that week hasn't started yet")
    if week < _first_week(thesis):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "week_of: that week is before your thesis group was formed")
    taken = db.scalar(
        select(WorkLog.id).where(
            WorkLog.thesis_id == thesis.id, WorkLog.student_id == user.id, WorkLog.week_start == week
        )
    )
    if taken is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "You already logged that week. Edit that entry instead")
    entry = WorkLog(
        thesis_id=thesis.id, student_id=user.id, week_start=week, hours=data.hours, description=data.description
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return _out(entry)


def _lock_entry(db: Session, user: User, log_id: int) -> WorkLog:
    entry = db.get(WorkLog, log_id)
    # Only the owner can change an entry; for everyone else it does not exist.
    if entry is None or entry.student_id != user.id:
        raise _missing("work log")
    _lock_thesis(db, user, entry.thesis_id, "work log")
    try:
        db.refresh(entry)  # re-read under the lock: it may have been deleted since the request began
    except InvalidRequestError:
        raise _missing("work log") from None
    return entry


def update(db: Session, user: User, log_id: int, data: WorkLogUpdate) -> WorkLogOut:
    entry = _lock_entry(db, user, log_id)
    entry.hours, entry.description = data.hours, data.description
    db.commit()
    db.refresh(entry)
    return _out(entry)


def delete(db: Session, user: User, log_id: int) -> None:
    db.delete(_lock_entry(db, user, log_id))
    db.commit()


def quiet(db: Session, user: User) -> list[QuietOut]:
    """Quiet members of the active theses this faculty member supervises or co-supervises (once joined)."""
    joined_co = (Thesis.co_supervisor_id == user.id) & Thesis.co_supervisor_accepted.is_(True) & Thesis.co_supervisor_approved.is_(True)
    theses = list(
        db.scalars(
            select(Thesis)
            .where(Thesis.status == ThesisStatus.active, or_(Thesis.supervisor_id == user.id, joined_co))
            .options(selectinload(Thesis.members))
        )
    )
    if not theses:
        return []
    # One query for every member's latest logged week.
    last = {
        (tid, sid): week
        for tid, sid, week in db.execute(
            select(WorkLog.thesis_id, WorkLog.student_id, func.max(WorkLog.week_start))
            .where(WorkLog.thesis_id.in_([t.id for t in theses]))
            .group_by(WorkLog.thesis_id, WorkLog.student_id)
        )
    }
    now_week = week_start(today())
    flagged = []
    for t in theses:
        for member in members(t):
            missed, is_quiet, note = _quiet_state(t, last.get((t.id, member.id)), now_week)
            if is_quiet:
                flagged.append(
                    QuietOut(
                        thesis_id=t.id,
                        thesis_code=t.code,
                        student=PersonOut.model_validate(member),
                        missed_weeks=missed,
                        last_logged_week=last.get((t.id, member.id)),
                        quiet_note=note,
                    )
                )
    return sorted(flagged, key=lambda q: (-q.missed_weeks, q.thesis_id))
