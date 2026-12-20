"""Marking rubrics (F18): the coordinator makes one rubric per phase (P1, P2, P3) from weighted criteria.

The weights are whole percents and must add up to exactly 100. Everyone signed in can read the rubrics (students
see what they are marked on, faculty and panel members mark with them); only the coordinator changes them.

Saving the same criteria again changes nothing (so a double click doesn't bump the version). Changing them replaces
all criteria and raises `version`, which panel grades (F20) record. Rubrics are kept across semesters.
"""

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.milestone import Phase
from app.models.rubric import Rubric, RubricCriterion
from app.models.user import Role, User
from app.schemas.rubric import REQUIRED_TOTAL, CriterionOut, RubricIn, RubricListOut, RubricOut
from app.schemas.thesis import PersonOut


def _out(phase: Phase, rubric: Rubric | None) -> RubricOut:
    if rubric is None:
        return RubricOut(phase=phase, is_set=False, version=0, criteria=[], total_weight=0, updated_at=None, updated_by=None)
    return RubricOut(
        phase=phase,
        is_set=True,
        version=rubric.version,
        criteria=[CriterionOut.model_validate(c) for c in rubric.criteria],
        total_weight=sum(c.weight for c in rubric.criteria),
        updated_at=rubric.updated_at,
        updated_by=rubric.updated_by and PersonOut.model_validate(rubric.updated_by),
    )


def list_rubrics(db: Session, user: User) -> RubricListOut:
    rows = {
        r.phase: r
        for r in db.scalars(select(Rubric).options(selectinload(Rubric.criteria), selectinload(Rubric.updated_by)))
    }
    return RubricListOut(rubrics=[_out(p, rows.get(p)) for p in Phase], can_edit=user.role == Role.coordinator)


def _check(data: RubricIn) -> None:
    """Rules the schema can't express as one readable sentence."""
    total = sum(c.weight for c in data.criteria)
    if total != REQUIRED_TOTAL:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"criteria: weights add up to {total}, they must add up to {REQUIRED_TOTAL}",
        )
    names = [c.name.casefold() for c in data.criteria]
    if len(names) != len(set(names)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "criteria: two criteria have the same name")


def _same(rubric: Rubric, data: RubricIn) -> bool:
    return [(c.name, c.description, c.weight) for c in rubric.criteria] == [
        (c.name, c.description, c.weight) for c in data.criteria
    ]


def _locked(db: Session, phase: Phase) -> Rubric | None:
    # Row lock, so two coordinator saves at once can't mix their criteria or skip a version number.
    return db.scalar(select(Rubric).where(Rubric.phase == phase).with_for_update())


def set_rubric(db: Session, user: User, phase: Phase, data: RubricIn) -> RubricOut:
    _check(data)
    rubric = _locked(db, phase)
    if rubric is not None and _same(rubric, data):
        return _out(phase, rubric)
    try:
        if rubric is None:
            rubric = Rubric(phase=phase, version=1)
            db.add(rubric)
            db.flush()  # a second first-time save of the same phase clashes on the primary key here
        else:
            rubric.version += 1
        rubric.criteria = [
            RubricCriterion(position=i, name=c.name, description=c.description, weight=c.weight)
            for i, c in enumerate(data.criteria)
        ]
        rubric.updated_by_id, rubric.updated_at = user.id, datetime.now(timezone.utc)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Someone else just saved this rubric. Reload and try again") from None
    db.refresh(rubric)
    return _out(phase, rubric)


def delete_rubric(db: Session, phase: Phase) -> None:
    rubric = _locked(db, phase)
    if rubric is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No rubric is set for {phase.value}")
    # When panel grades exist (F20), refuse here: a graded phase must keep the rubric it was marked with.
    db.delete(rubric)
    db.commit()
