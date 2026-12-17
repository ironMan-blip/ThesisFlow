from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.milestone import Phase
from app.models.semester import Semester
from app.models.thesis import Thesis, ThesisStatus
from app.models.user import Role, User
from app.schemas.semester import (
    BulkStepsUpdateIn,
    SemesterCreateIn,
    SemesterOut,
    StepKey,
    StepStateOut,
)
from app.services import progress_service

STEP_METADATA: list[tuple[StepKey, str, str, str]] = [
    ("form_group", "form_group_open", "Form group", "Students can create groups, send invitations, and join or leave teams."),
    ("pick_supervisor", "pick_supervisor_open", "Pick supervisor", "Groups can request supervisors and add co-supervisors."),
    ("P1", "p1_open", "Pre-Thesis 1 (P1)", "P1 registration and P1 proposal submissions are active."),
    ("P2", "p2_open", "Pre-Thesis 2 (P2)", "P2 progress report uploads and submissions are active."),
    ("P3", "p3_open", "Final Thesis (P3)", "P3 final report uploads and submissions are active."),
    ("defense", "defense_open", "Final defense", "Defense scheduling and final defense evaluations are active."),
]

STEP_TO_ATTR: dict[StepKey, str] = {key: attr for key, attr, _, _ in STEP_METADATA}


def get_active_semester(db: Session) -> Semester:
    return progress_service.ensure_semester(db)


def list_semesters(db: Session) -> list[Semester]:
    return list(db.scalars(select(Semester).order_by(Semester.id.desc())))


def serialize_semester(
    semester: Semester,
    user: User | None = None,
    rollover_summary: dict[str, int] | None = None,
) -> SemesterOut:
    opens, closes = (
        (semester.registration_opens_at, semester.registration_closes_at)
        if semester.registration_opens_at and semester.registration_closes_at
        else (semester.started_at, semester.started_at + progress_service.REGISTRATION_WINDOW)
    )
    steps = [
        StepStateOut(
            key=key,
            label=label,
            description=desc,
            is_open=bool(getattr(semester, attr)),
        )
        for key, attr, label, desc in STEP_METADATA
    ]
    return SemesterOut(
        id=semester.id,
        name=semester.name,
        started_at=semester.started_at,
        registration_opens_at=opens,
        registration_closes_at=closes,
        form_group_open=semester.form_group_open,
        pick_supervisor_open=semester.pick_supervisor_open,
        p1_open=semester.p1_open,
        p2_open=semester.p2_open,
        p3_open=semester.p3_open,
        defense_open=semester.defense_open,
        steps=steps,
        can_edit=bool(user and user.role == Role.coordinator),
        rollover_summary=rollover_summary,
    )


def _deadline_running(db: Session, phase: Phase, staying_only: bool = False) -> bool:
    """Whether a group in this phase is held to a deadline whose grace hasn't ended. staying_only: only groups that
    haven't submitted, the ones a rollover leaves in this phase (progress_service.next_semester)."""
    now = datetime.now(timezone.utc)
    theses = db.scalars(select(Thesis).where(Thesis.status == ThesisStatus.active, Thesis.phase == phase)).all()
    return any(
        s.closes_at is not None and now <= s.closes_at and progress_service.held_to(t, s.closes_at)
        and not (staying_only and s.submitted_at)
        for t, s in zip(theses, progress_service.thesis_standings(db, theses, now).values())
    )


def _require_closable(db: Session, step: StepKey, staying_only: bool = False) -> None:
    # A closed phase refuses uploads, but a missed deadline still freezes the group: so no closing mid-deadline.
    if step in ("P1", "P2", "P3") and _deadline_running(db, Phase(step), staying_only):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"A {step} deadline is still running, so {step} can't be closed until its grace period ends",
        )


def _locked_current(db: Session) -> Semester:
    # Row lock: milestone_service.set_milestone takes it too, so a deadline can't be set while a phase is being closed.
    semester = get_active_semester(db)
    db.refresh(semester, with_for_update=True)
    return semester


def create_semester(db: Session, data: SemesterCreateIn) -> tuple[Semester, dict[str, int] | None]:
    # Checked before the rollover, which commits: groups that submitted move on, the others keep their deadline.
    for step in ("P1", "P2", "P3"):
        if not getattr(data, STEP_TO_ATTR[step]):
            _require_closable(db, step, staying_only=True)
    opens_at = data.registration_opens_at
    closes_at = data.registration_closes_at

    if (opens_at is None) != (closes_at is None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Provide both P1 registration open and close times, or leave both blank",
        )
    if opens_at and closes_at and closes_at <= opens_at:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "P1 registration must close after it opens",
        )

    # Always the rollover: a new semester without it would leave every group's submissions on the old semester's
    # milestones (as if nothing was handed in) and keep last semester's P1 registrations.
    rollover_summary = progress_service.next_semester(db)
    semester = get_active_semester(db)
    semester.name = data.name

    semester.registration_opens_at = opens_at
    semester.registration_closes_at = closes_at
    semester.form_group_open = data.form_group_open
    semester.pick_supervisor_open = data.pick_supervisor_open
    semester.p1_open = data.p1_open
    semester.p2_open = data.p2_open
    semester.p3_open = data.p3_open
    semester.defense_open = data.defense_open

    db.commit()
    db.refresh(semester)
    return semester, rollover_summary


def set_step(db: Session, step: StepKey, is_open: bool) -> Semester:
    semester = _locked_current(db)
    attr = STEP_TO_ATTR[step]
    if not is_open and getattr(semester, attr):
        _require_closable(db, step)
    setattr(semester, attr, is_open)
    db.commit()
    db.refresh(semester)
    return semester


def update_steps(db: Session, data: BulkStepsUpdateIn) -> Semester:
    semester = _locked_current(db)
    updates = data.model_dump(exclude_none=True)
    for step_key, val in updates.items():
        if not val and getattr(semester, STEP_TO_ATTR[step_key]):
            _require_closable(db, step_key)
        setattr(semester, STEP_TO_ATTR[step_key], val)  # type: ignore[index]
    db.commit()
    db.refresh(semester)
    return semester


def is_step_open(db: Session, step: StepKey) -> bool:
    semester = progress_service.current_semester(db)
    if semester is None:
        return True
    return bool(getattr(semester, STEP_TO_ATTR[step]))


def is_phase_open(db: Session, phase: Phase) -> bool:
    semester = progress_service.current_semester(db)
    if semester is None:
        return True
    return semester.is_phase_open(phase)


def require_step_open(db: Session, step: StepKey) -> None:
    if not is_step_open(db, step):
        labels = {key: label for key, _, label, _ in STEP_METADATA}
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{labels[step]} is currently closed by the coordinator",
        )