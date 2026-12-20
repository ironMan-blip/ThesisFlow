from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, require_roles
from app.models.user import Role, User
from app.schemas.extension import DecisionIn, ExtensionIn, ExtensionsOut, OpinionIn
from app.services import extension_service

router = APIRouter(prefix="/api/extensions", tags=["extensions"])


@router.get("", response_model=ExtensionsOut)
def overview(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return extension_service.overview(db, user)


@router.post("", response_model=ExtensionsOut, status_code=201)
def ask(data: ExtensionIn, user: User = Depends(require_roles(Role.student)), db: Session = Depends(get_db)):
    return extension_service.ask(db, user, data)


@router.post("/{request_id}/opinion", response_model=ExtensionsOut)
def give_opinion(
    request_id: int, data: OpinionIn, user: User = Depends(require_roles(Role.faculty)), db: Session = Depends(get_db)
):
    return extension_service.give_opinion(db, user, request_id, data.supports, data.note)


@router.post("/{request_id}/decision", response_model=ExtensionsOut)
def decide(
    request_id: int, data: DecisionIn, user: User = Depends(require_roles(Role.coordinator)), db: Session = Depends(get_db)
):
    return extension_service.decide(db, user, request_id, data.approve)
