"""Supervisor requests (F8): a group names up to MAX_CHOICES supervisors in order, and they are asked one at a time.

The supervisor being asked is `theses.supervisor_id` (so the faculty inbox, badge and access rules in thesis_service work
as before). When they decline, don't answer within REPLY_WINDOW, are full or are being deleted, the next choice is asked.
When none is left the group is *queued*: pending with no supervisor, and the coordinator places it.

Limits: a supervisor is full when the groups they supervise now (formed or active) reach their limit: their own
(FacultyProfile.max_groups), else the coordinator's default (SupervisionSettings). A full supervisor is skipped, and
when accepting a group makes someone full, every other group still asking them moves on. Accepting never goes past a limit.

Every step is written to the allocation log. Callers hold the thesis row lock, like the rest of thesis_service. This is
the one place the coordinator sees a group (name, members and choices, to place it), never its thesis content.
"""

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.supervision import (
    MAX_CHOICES,
    REPLY_WINDOW,
    AllocationEvent,
    FacultyProfile,
    RequestState,
    SupervisionSettings,
    SupervisorRequest,
)
from app.models.thesis import FORMED, Thesis, ThesisStatus
from app.models.user import Role, User
from app.schemas.supervision import (
    AllocationOut,
    CapacityOut,
    EventOut,
    QueuedGroupOut,
    SupervisorLoadOut,
)
from app.schemas.thesis import ChoiceOut, PersonOut, SupervisorOption
from app.services import notification_service

LOG_ROWS = 100


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _person(user: User | None) -> PersonOut | None:
    return user and PersonOut.model_validate(user)


# ---- limits and load ----------------------------------------------------------------------------------------


def available(user: User | None) -> bool:
    """Can still be asked: an approved faculty account that isn't scheduled for deletion."""
    return user is not None and user.role == Role.faculty and user.approved and user.deletion_approved_at is None


def available_faculty(db: Session) -> list[User]:
    return list(
        db.scalars(
            select(User)
            .where(Role.faculty == User.role, User.approved.is_(True), User.deletion_approved_at.is_(None))
            .order_by(User.full_name)
        )
    )


def _default_limit(db: Session) -> int | None:
    return db.scalar(select(SupervisionSettings.default_limit).order_by(SupervisionSettings.id).limit(1))


def _overrides(db: Session) -> dict[int, int]:
    return {uid: n for uid, n in db.execute(select(FacultyProfile.user_id, FacultyProfile.max_groups)) if n is not None}


def _loads(db: Session) -> dict[int, int]:
    """Groups each supervisor has now: formed or active."""
    rows = db.execute(
        select(Thesis.supervisor_id, func.count(Thesis.id))
        .where(Thesis.status.in_(FORMED), Thesis.supervisor_id.is_not(None))
        .group_by(Thesis.supervisor_id)
    )
    return {uid: n for uid, n in rows}


def _asked_counts(db: Session) -> dict[int, int]:
    rows = db.execute(
        select(SupervisorRequest.supervisor_id, func.count(SupervisorRequest.id))
        .where(SupervisorRequest.state == RequestState.asked)
        .group_by(SupervisorRequest.supervisor_id)
    )
    return {uid: n for uid, n in rows}


def limit_for(db: Session, supervisor_id: int) -> int | None:
    own = db.scalar(select(FacultyProfile.max_groups).where(FacultyProfile.user_id == supervisor_id))
    return own if own is not None else _default_limit(db)


def load(db: Session, supervisor_id: int) -> int:
    return _loads(db).get(supervisor_id, 0)


def is_full(db: Session, supervisor_id: int) -> bool:
    limit = limit_for(db, supervisor_id)
    return limit is not None and load(db, supervisor_id) >= limit


def capacity(db: Session, member: User) -> CapacityOut:
    limit, used = limit_for(db, member.id), load(db, member.id)
    return CapacityOut(
        limit=limit,
        load=used,
        free=None if limit is None else max(0, limit - used),
        full=limit is not None and used >= limit,
        asked=_asked_counts(db).get(member.id, 0),
    )


def options(db: Session) -> list[SupervisorOption]:
    """Who a group can pick, with how full each supervisor is."""
    default, overrides, loads = _default_limit(db), _overrides(db), _loads(db)
    out = []
    for f in available_faculty(db):
        limit = overrides.get(f.id, default)
        used = loads.get(f.id, 0)
        out.append(
            SupervisorOption(
                **PersonOut.model_validate(f).model_dump(), load=used, limit=limit, full=limit is not None and used >= limit
            )
        )
    return out


# ---- the log ------------------------------------------------------------------------------------------------


def record(db: Session, event: str, thesis: Thesis, supervisor: User | None = None, actor: User | None = None, detail: str = "") -> None:
    db.add(
        AllocationEvent(
            thesis_id=thesis.id,
            group_name=(thesis.group_name or "Unnamed group")[:60],
            supervisor_id=supervisor.id if supervisor else None,
            actor_id=actor.id if actor else None,
            event=event,
            detail=detail,
        )
    )
    _notify(db, event, thesis, supervisor)


def _notify(db: Session, event: str, thesis: Thesis, supervisor: User | None) -> None:
    # Queried, not thesis.members: that view-only list may be cached from before the members were set.
    members = list(db.scalars(select(User).where(User.thesis_id == thesis.id)))
    group = thesis.group_name or "A group"
    name = supervisor.full_name if supervisor else "The supervisor"
    if event == "asked":
        notification_service.notify(db, [supervisor], "Supervision request", f"{group} asked you to supervise their thesis.", "/theses")
    elif event == "cancelled":
        notification_service.notify(db, [supervisor], "Request withdrawn", f"{group} withdrew their supervision request.", "/theses")
    elif event in ("accepted", "placed"):
        notification_service.notify(db, members, "Supervisor confirmed", f"{name} will supervise your group.", "/thesis")
    elif event in (RequestState.declined.value, RequestState.expired.value):
        how = "declined" if event == RequestState.declined.value else "did not reply to"
        notification_service.notify(db, members, "Supervisor request moved on", f"{name} {how} your request.", "/thesis")
    elif event == "queued":
        notification_service.notify(
            db, members, "Waiting for placement", "None of your supervisor choices could take your group. The coordinator will place it.", "/thesis"
        )
        coordinators = db.scalars(select(User).where(User.role == Role.coordinator))
        notification_service.notify(db, coordinators, "Group needs a supervisor", f"{group} is waiting in the queue.", "/allocation")


# ---- the chain of choices -----------------------------------------------------------------------------------


def _requests(db: Session, thesis_id: int) -> list[SupervisorRequest]:
    return list(
        db.scalars(
            select(SupervisorRequest)
            .where(SupervisorRequest.thesis_id == thesis_id)
            .options(selectinload(SupervisorRequest.supervisor))
            .order_by(SupervisorRequest.rank)
            .execution_options(populate_existing=True)
        )
    )


def choices_of(db: Session, thesis: Thesis) -> list[ChoiceOut]:
    return [
        ChoiceOut(rank=r.rank, supervisor=_person(r.supervisor), state=r.state, note=r.note, reply_by=r.reply_by)
        for r in _requests(db, thesis.id)
    ]


def asked_for(db: Session, thesis_ids: list[int], supervisor_id: int) -> dict[int, SupervisorRequest]:
    """The request each of these theses currently has open with this supervisor."""
    rows = db.scalars(
        select(SupervisorRequest).where(
            SupervisorRequest.thesis_id.in_(thesis_ids),
            SupervisorRequest.supervisor_id == supervisor_id,
            SupervisorRequest.state == RequestState.asked,
        )
    )
    return {r.thesis_id: r for r in rows}


def start(db: Session, thesis: Thesis, supervisors: list[User], actor: User) -> None:
    """A new group request: store the ordered choices, then ask the first one that can take the group."""
    db.add(thesis)
    db.flush()
    for rank, supervisor in enumerate(supervisors[:MAX_CHOICES], start=1):
        db.add(SupervisorRequest(thesis_id=thesis.id, supervisor_id=supervisor.id, rank=rank))
    record(db, "requested", thesis, actor=actor, detail=", ".join(s.full_name for s in supervisors)[:120])
    db.flush()
    advance(db, thesis)


def advance(db: Session, thesis: Thesis, outcome: RequestState | None = None, note: str = "", actor: User | None = None) -> None:
    """Close the request being asked (if any) with `outcome`, then ask the next choice that can take the group, or queue it."""
    requests = _requests(db, thesis.id)
    current = next((r for r in requests if r.state == RequestState.asked), None)
    if current is not None:
        outcome = outcome or RequestState.skipped
        current.state, current.decided_at, current.note = outcome, _now(), note
        record(db, outcome.value, thesis, supervisor=current.supervisor, actor=actor, detail=note)
    for r in requests:
        if r.state != RequestState.waiting:
            continue
        why = "unavailable" if not available(r.supervisor) else "full" if is_full(db, r.supervisor_id) else None
        if why:
            r.state, r.decided_at, r.note = RequestState.skipped, _now(), why
            record(db, "skipped", thesis, supervisor=r.supervisor, detail=why)
            continue
        r.state, r.asked_at = RequestState.asked, _now()
        thesis.supervisor = r.supervisor
        record(db, "asked", thesis, supervisor=r.supervisor)
        db.flush()
        return
    thesis.supervisor = None  # nobody left to ask: the coordinator places it
    record(db, "queued", thesis)
    db.flush()


def in_queue(thesis: Thesis | None) -> bool:
    return thesis is not None and thesis.status == ThesisStatus.pending and thesis.supervisor_id is None


def accept(db: Session, thesis: Thesis, member: User) -> None:
    """The asked supervisor forms the group. Refused if they are at their limit; if this fills them up, the other
    groups still asking them move on."""
    db.scalar(select(User).where(User.id == member.id).with_for_update())  # one acceptance at a time per supervisor
    limit = limit_for(db, member.id)
    if limit is not None and load(db, member.id) >= limit:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"You already supervise {limit} {'group' if limit == 1 else 'groups'}, your limit"
        )
    for r in _requests(db, thesis.id):
        if r.state == RequestState.asked and r.supervisor_id == member.id:
            r.state, r.decided_at = RequestState.accepted, _now()
        elif r.state == RequestState.waiting:
            r.state, r.decided_at, r.note = RequestState.skipped, _now(), "not needed"
    thesis.status = ThesisStatus.formed  # active, with a thesis ID, once it registers for P1
    # A co-supervisor named on an older request was part of what the supervisor just accepted.
    thesis.co_supervisor_approved = thesis.co_supervisor_id is not None
    record(db, "accepted", thesis, supervisor=member, actor=member)
    db.flush()
    settle(db, member.id)


def settle(db: Session, supervisor_id: int) -> None:
    """If the supervisor is full, every group still asking them moves on to its next choice."""
    if not is_full(db, supervisor_id):
        return
    ids = db.scalars(
        select(SupervisorRequest.thesis_id).where(
            SupervisorRequest.supervisor_id == supervisor_id, SupervisorRequest.state == RequestState.asked
        )
    ).all()
    for thesis_id in ids:
        thesis = db.scalar(select(Thesis).where(Thesis.id == thesis_id).with_for_update())
        if thesis is not None and thesis.status == ThesisStatus.pending:
            advance(db, thesis, RequestState.skipped, note="full")


def settle_all(db: Session) -> None:
    for supervisor_id in _asked_counts(db):
        settle(db, supervisor_id)


def advance_overdue(db: Session) -> int:
    """Background job: a supervisor who hasn't answered within REPLY_WINDOW is skipped. Returns how many moved on."""
    cutoff = _now() - REPLY_WINDOW
    ids = db.scalars(
        select(SupervisorRequest.thesis_id).where(SupervisorRequest.state == RequestState.asked, SupervisorRequest.asked_at < cutoff)
    ).all()
    moved = 0
    for thesis_id in ids:
        thesis = db.scalar(select(Thesis).where(Thesis.id == thesis_id).with_for_update().execution_options(populate_existing=True))
        if thesis is None or thesis.status != ThesisStatus.pending:
            db.commit()  # nothing to change; releases the row lock
            continue
        asked = next((r for r in _requests(db, thesis_id) if r.state == RequestState.asked), None)
        if asked is None or asked.asked_at >= cutoff:  # answered while we looked
            db.commit()
            continue
        advance(db, thesis, RequestState.expired)
        db.commit()
        moved += 1
    return moved


def drop_asked(db: Session, member: User) -> None:
    """Their account is being deleted: every group still asking them moves on, as if they had declined."""
    ids = db.scalars(
        select(SupervisorRequest.thesis_id).where(
            SupervisorRequest.supervisor_id == member.id, SupervisorRequest.state == RequestState.asked
        )
    ).all()
    for thesis_id in ids:
        thesis = db.scalar(select(Thesis).where(Thesis.id == thesis_id).with_for_update())
        if thesis is not None and thesis.status == ThesisStatus.pending:
            advance(db, thesis, RequestState.skipped, note="unavailable")


# ---- the coordinator: limits, queue, placement --------------------------------------------------------------


def _queue_rows(db: Session) -> list[Thesis]:
    return list(
        db.scalars(
            select(Thesis)
            .where(Thesis.status == ThesisStatus.pending, Thesis.supervisor_id.is_(None))
            .options(selectinload(Thesis.members), selectinload(Thesis.group))
            .order_by(Thesis.created_at, Thesis.id)
        )
    )


def overview(db: Session) -> AllocationOut:
    default, overrides, loads, asked = _default_limit(db), _overrides(db), _loads(db), _asked_counts(db)
    supervisors = []
    for f in available_faculty(db):
        limit = overrides.get(f.id, default)
        used = loads.get(f.id, 0)
        supervisors.append(
            SupervisorLoadOut(
                **PersonOut.model_validate(f).model_dump(),
                load=used,
                limit=limit,
                has_override=f.id in overrides,
                full=limit is not None and used >= limit,
                asked=asked.get(f.id, 0),
            )
        )
    events = db.scalars(
        select(AllocationEvent)
        .options(selectinload(AllocationEvent.supervisor), selectinload(AllocationEvent.actor))
        .order_by(AllocationEvent.id.desc())
        .limit(LOG_ROWS)
    )
    return AllocationOut(
        default_limit=default,
        supervisors=supervisors,
        queue=[
            QueuedGroupOut(
                thesis_id=t.id,
                group_name=t.group_name,
                members=[PersonOut.model_validate(m) for m in t.members],
                requested_at=t.created_at,
                choices=choices_of(db, t),
            )
            for t in _queue_rows(db)
        ],
        log=[
            EventOut(
                id=e.id, created_at=e.created_at, event=e.event, group_name=e.group_name,
                supervisor=_person(e.supervisor), actor=_person(e.actor), detail=e.detail,
            )
            for e in events
        ],
    )


def set_default_limit(db: Session, limit: int) -> AllocationOut:
    row = db.scalar(select(SupervisionSettings).order_by(SupervisionSettings.id).limit(1))
    if row is None:
        db.add(SupervisionSettings(default_limit=limit))
    else:
        row.default_limit = limit
    db.flush()
    settle_all(db)  # a lower limit can fill supervisors that groups are still asking
    db.commit()
    return overview(db)


def clear_default_limit(db: Session) -> AllocationOut:
    for row in db.scalars(select(SupervisionSettings)):
        db.delete(row)
    db.commit()
    return overview(db)


def _faculty_or_404(db: Session, supervisor_id: int) -> User:
    member = db.get(User, supervisor_id)
    if member is None or member.role != Role.faculty or not member.approved:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No faculty member with that id")
    return member


def set_limit(db: Session, supervisor_id: int, limit: int) -> AllocationOut:
    _faculty_or_404(db, supervisor_id)
    profile = db.get(FacultyProfile, supervisor_id)
    if profile is None:
        db.add(FacultyProfile(user_id=supervisor_id, max_groups=limit))
    else:
        profile.max_groups = limit
    db.flush()
    settle(db, supervisor_id)
    db.commit()
    return overview(db)


def clear_limit(db: Session, supervisor_id: int) -> AllocationOut:
    _faculty_or_404(db, supervisor_id)
    profile = db.get(FacultyProfile, supervisor_id)
    if profile is not None:
        profile.max_groups = None
        db.flush()
        settle(db, supervisor_id)  # the default may be lower than their own limit was
    db.commit()
    return overview(db)


def place(db: Session, coordinator: User, thesis_id: int, supervisor_id: int) -> AllocationOut:
    """Put a queued group with a supervisor who has room. The group is formed, as if they had accepted."""
    thesis = db.scalar(select(Thesis).where(Thesis.id == thesis_id).with_for_update().execution_options(populate_existing=True))
    if thesis is None or not in_queue(thesis):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No queued group with that id")
    supervisor = db.scalar(select(User).where(User.id == supervisor_id).with_for_update())
    if not available(supervisor):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose an available faculty member")
    limit = limit_for(db, supervisor.id)
    if limit is not None and load(db, supervisor.id) >= limit:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"{supervisor.full_name} already supervises {limit} {'group' if limit == 1 else 'groups'}, their limit"
        )
    for r in _requests(db, thesis.id):
        if r.state == RequestState.waiting:
            r.state, r.decided_at, r.note = RequestState.skipped, _now(), "placed"
    thesis.supervisor = supervisor
    thesis.status = ThesisStatus.formed
    thesis.co_supervisor_approved = False
    record(db, "placed", thesis, supervisor=supervisor, actor=coordinator)
    db.flush()
    settle(db, supervisor.id)
    db.commit()
    return overview(db)
