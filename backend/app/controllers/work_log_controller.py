from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, require_roles
from app.models.user import Role, User
from app.schemas.work_log import QuietOut, WorkLogIn, WorkLogListOut, WorkLogOut, WorkLogUpdate
from app.services import work_log_service

router = APIRouter(prefix="/api/work-logs", tags=["work logs"])
student = require_roles(Role.student)
faculty = require_roles(Role.faculty)


@router.get("/mine", response_model=WorkLogListOut)
def mine(user: User = Depends(student), db: Session = Depends(get_db)):
    return work_log_service.mine(db, user)


@router.get("/quiet", response_model=list[QuietOut])
def quiet(user: User = Depends(faculty), db: Session = Depends(get_db)):
    return work_log_service.quiet(db, user)


@router.get("/thesis/{thesis_id}", response_model=WorkLogListOut)
def for_thesis(thesis_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return work_log_service.for_thesis(db, user, thesis_id)


@router.post("/mine", response_model=WorkLogOut, status_code=status.HTTP_201_CREATED)
def create(data: WorkLogIn, user: User = Depends(student), db: Session = Depends(get_db)):
    return work_log_service.create(db, user, data)


@router.put("/{log_id}", response_model=WorkLogOut)
def update(log_id: int, data: WorkLogUpdate, user: User = Depends(student), db: Session = Depends(get_db)):
    return work_log_service.update(db, user, log_id, data)


@router.delete("/{log_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(log_id: int, user: User = Depends(student), db: Session = Depends(get_db)):
    work_log_service.delete(db, user, log_id)
