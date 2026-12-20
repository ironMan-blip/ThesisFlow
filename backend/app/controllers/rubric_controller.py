from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, require_roles
from app.models.milestone import Phase
from app.models.user import Role, User
from app.schemas.rubric import RubricIn, RubricListOut, RubricOut
from app.services import rubric_service

router = APIRouter(prefix="/api/rubrics", tags=["rubrics"])
coordinator = require_roles(Role.coordinator)


@router.get("", response_model=RubricListOut)
def rubrics(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return rubric_service.list_rubrics(db, user)


@router.put("/{phase}", response_model=RubricOut)
def set_rubric(phase: Phase, data: RubricIn, user: User = Depends(coordinator), db: Session = Depends(get_db)):
    return rubric_service.set_rubric(db, user, phase, data)


@router.delete("/{phase}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(coordinator)])
def delete_rubric(phase: Phase, db: Session = Depends(get_db)):
    rubric_service.delete_rubric(db, phase)
