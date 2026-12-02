from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, require_roles
from app.models.user import Role, User
from app.schemas.novelty import AlertListOut, RunsOut
from app.services import novelty_service

router = APIRouter(prefix="/api/novelty", tags=["novelty"])
student = require_roles(Role.student)
coordinator = require_roles(Role.coordinator)


# A student's own group
@router.get("/mine", response_model=AlertListOut)
def mine(user: User = Depends(student), db: Session = Depends(get_db)):
    return novelty_service.mine(db, user)


@router.post("/mine/read", response_model=AlertListOut)
def mark_mine_read(user: User = Depends(student), db: Session = Depends(get_db)):
    return novelty_service.mark_read_mine(db, user)


# A thesis's alerts: its supervisor and joined co-supervisor (everyone else, the coordinator too, gets 404)
@router.get("/thesis/{thesis_id}", response_model=AlertListOut)
def for_thesis(thesis_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return novelty_service.for_thesis(db, user, thesis_id)


@router.post("/thesis/{thesis_id}/read", response_model=AlertListOut)
def mark_thesis_read(thesis_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return novelty_service.mark_read_thesis(db, user, thesis_id)


# The coordinator sees the checks, never a topic or a paper
@router.get("/runs", response_model=RunsOut)
def runs(user: User = Depends(coordinator), db: Session = Depends(get_db)):
    return novelty_service.runs(db)


@router.post("/runs", response_model=RunsOut, status_code=202)
def request_run(user: User = Depends(coordinator), db: Session = Depends(get_db)):
    return novelty_service.request_run(db, user)
