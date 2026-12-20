"""Deadline extensions (F15). A group member asks for up to MAX_EXTENSION_DAYS more days on the group's phase deadline,
the group's supervisor approves or rejects it (with an optional note), and that decision is final. The coordinator
sees every request but doesn't take part. Approval moves only that group's due date (progress_service.extend). One open request per group at a time, and one
approved extension per deadline, so the rollover (which waits for a running one) is held up by MAX_EXTENSION_DAYS at
most; open requests lapse at the semester rollover."""

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.models.extension import OPEN, ExtensionRequest, ExtensionState
from app.models.semester import Semester
from app.models.thesis import Thesis, ThesisStatus
from app.models.user import Role, User
from app.schemas.extension import ExtensionIn, ExtensionOut, ExtensionsOut
from app.services import notification_service, progress_service

LINK = "/extensions"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _block(db: Session, thesis: Thesis | None) -> str | None:
    """Why this group can't be given more time now, or None. Checked on asking and again on approval."""
    if thesis is None or thesis.status != ThesisStatus.active:
        return "Only a thesis group registered for its phase can ask for more time"
    s = progress_service.thesis_standing(db, thesis)
    phase = thesis.phase.value
    if s.template is None:
        return f"The {phase} deadline isn't set yet"
    if thesis.frozen_at is not None:
        return "Your group is frozen after missing its deadline"
    if not progress_service.held_to(thesis, s.closes_at):
        return f"Your group has no {phase} deadline this semester"
    if s.submitted_at is not None:
        return f"Your group already submitted {phase}"
    if s.group_milestone is not None and s.group_milestone.extended_due_at is not None:
        return f"Your group already got an extension on its {phase} deadline"
    return None


def _hold_semester(db: Session) -> None:
    """Share-lock the current semester, which the rollover locks first: an ask or decision and a rollover then run one
    after the other, so a request can't slip past lapse_open, nor an approval past the rollover's running-extension check."""
    db.scalar(select(Semester).order_by(Semester.id.desc()).limit(1).with_for_update(read=True))


def _open(db: Session, thesis_id: int) -> ExtensionRequest | None:
    return db.scalar(select(ExtensionRequest).where(ExtensionRequest.thesis_id == thesis_id, ExtensionRequest.state.in_(OPEN)))


def _ask_block(db: Session, user: User) -> str | None:
    if _open(db, user.thesis_id or 0) is not None:
        return "Your group already has a request waiting for a decision"
    return _block(db, user.thesis)


def _out(r: ExtensionRequest, user: User) -> ExtensionOut:
    t = r.thesis
    return ExtensionOut(
        id=r.id, group_name=t.group_name, thesis_code=t.code, phase=r.phase, days=r.days, reason=r.reason,
        requested_by=r.requested_by and r.requested_by.full_name, created_at=r.created_at, state=r.state,
        supervisor_name=t.supervisor and t.supervisor.full_name, supervisor_note=r.supervisor_note,
        decided_at=r.decided_at, new_due_at=r.new_due_at,
        can_decide=r.state == ExtensionState.supervisor and user.id == t.supervisor_id,
    )


def overview(db: Session, user: User) -> ExtensionsOut:
    """Students: their group's requests. Faculty: requests from groups they supervise. Coordinator: every request
    (read only)."""
    q = select(ExtensionRequest).options(
        selectinload(ExtensionRequest.thesis).selectinload(Thesis.group),
        selectinload(ExtensionRequest.thesis).selectinload(Thesis.supervisor),
        selectinload(ExtensionRequest.requested_by),
    ).order_by(ExtensionRequest.id.desc())
    if user.role == Role.student:
        q = q.where(ExtensionRequest.thesis_id == (user.thesis_id or 0))
    elif user.role == Role.faculty:
        q = q.where(ExtensionRequest.thesis.has(Thesis.supervisor_id == user.id))
    out = ExtensionsOut(requests=[_out(r, user) for r in db.scalars(q)])
    if user.role == Role.student:
        out.ask_block = _ask_block(db, user)
        out.can_ask = out.ask_block is None
    return out


def ask(db: Session, user: User, data: ExtensionIn) -> ExtensionsOut:
    _hold_semester(db)
    if user.thesis_id is not None:
        db.get(Thesis, user.thesis_id, with_for_update=True)  # two members asking at once: the second sees the first
    if block := _ask_block(db, user):
        raise HTTPException(status.HTTP_409_CONFLICT, block)
    thesis = user.thesis
    db.add(ExtensionRequest(
        thesis_id=thesis.id, semester_id=progress_service.current_semester_id(db), phase=thesis.phase,
        requested_by_id=user.id, days=data.days, reason=data.reason,
    ))
    notification_service.notify(
        db, [thesis.supervisor], "Deadline extension request",
        f"{thesis.group_name or 'A group you supervise'} asked for {data.days} more days on {thesis.phase.value}. "
        "Approve or reject it on the Deadline extensions page.", LINK,
    )
    db.commit()
    return overview(db, user)


def decide(db: Session, user: User, request_id: int, approve: bool, note: str) -> ExtensionsOut:
    """The group's supervisor approves or rejects; final either way. Approval moves the group's due date at once."""
    _hold_semester(db)  # after a rollover that ran first, the request is lapsed and refused below
    r = db.scalar(select(ExtensionRequest).where(ExtensionRequest.id == request_id).with_for_update())
    thesis = r and db.get(Thesis, r.thesis_id, with_for_update=True)
    if r is None or r.state != ExtensionState.supervisor or thesis.supervisor_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No request with that id is waiting for you")
    if approve:
        if block := _block(db, thesis):
            raise HTTPException(status.HTTP_409_CONFLICT, f"Can't extend now: {block[0].lower()}{block[1:]}")
        r.new_due_at = progress_service.extend(db, thesis, r.days)
    r.state, r.decided_at, r.supervisor_note = (ExtensionState.approved if approve else ExtensionState.rejected), _now(), note
    body = (
        f"Your {r.phase.value} deadline is now {notification_service.dhaka(r.new_due_at)}." if approve
        else f"{user.full_name} turned down the request for {r.days} more days on {r.phase.value}."
    ) + (f" Note: {note}" if note else "")
    notification_service.notify(
        db, notification_service.thesis_people(thesis, user), f"Deadline extension {'approved' if approve else 'rejected'}", body, LINK,
    )
    db.commit()
    return overview(db, user)


def lapse_open(db: Session) -> None:
    """At the semester rollover: an undecided request was for the phase deadline that is ending. No commit."""
    db.execute(update(ExtensionRequest).where(ExtensionRequest.state.in_(OPEN)).values(state=ExtensionState.lapsed))


def count_waiting(db: Session, user: User) -> int:
    """Requests waiting for this supervisor's decision."""
    return db.scalar(select(func.count(ExtensionRequest.id)).where(
        ExtensionRequest.state == ExtensionState.supervisor, ExtensionRequest.thesis.has(Thesis.supervisor_id == user.id)
    ))
