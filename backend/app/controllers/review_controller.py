from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_roles
from app.models.user import Role, User
from app.schemas.proposal import CommentIn, ReviewIn, ThreadIn
from app.schemas.thesis import ReviewBoardOut
from app.services import review_service

# Proposal review (F13). The page reads GET /review; each write returns nothing and the page reloads it.
router = APIRouter(prefix="/api/proposals", tags=["review"])
faculty = require_roles(Role.faculty)
member = require_roles(Role.faculty, Role.student)


@router.get("/review", response_model=ReviewBoardOut)
def board(user: User = Depends(member), db: Session = Depends(get_db)):
    return review_service.board(db, user)


@router.put("/versions/{version_id}/review", status_code=status.HTTP_204_NO_CONTENT)
def review(version_id: int, data: ReviewIn, user: User = Depends(faculty), db: Session = Depends(get_db)):
    review_service.review(db, user, version_id, data.status, data.note)


@router.post("/versions/{version_id}/threads", status_code=status.HTTP_204_NO_CONTENT)
def open_thread(version_id: int, data: ThreadIn, user: User = Depends(faculty), db: Session = Depends(get_db)):
    review_service.open_thread(db, user, version_id, data.section, data.body)


@router.post("/threads/{thread_id}/comments", status_code=status.HTTP_204_NO_CONTENT)
def reply(thread_id: int, data: CommentIn, user: User = Depends(member), db: Session = Depends(get_db)):
    review_service.reply(db, user, thread_id, data.body)


@router.post("/threads/{thread_id}/resolve", status_code=status.HTTP_204_NO_CONTENT)
def resolve(thread_id: int, user: User = Depends(faculty), db: Session = Depends(get_db)):
    review_service.resolve(db, user, thread_id)
