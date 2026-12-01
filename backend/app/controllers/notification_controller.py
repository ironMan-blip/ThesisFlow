from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models.user import User
from app.schemas.notification import EmailSettingIn, NotificationsOut
from app.services import notification_service

# Notifications (F14): the bell reads GET /notifications; every user has their own.
router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("", response_model=NotificationsOut)
def inbox(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return notification_service.inbox(db, user)


@router.post("/read", status_code=status.HTTP_204_NO_CONTENT)
def read_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    notification_service.mark_read(db, user)


@router.post("/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def read_one(notification_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    notification_service.mark_read(db, user, notification_id)


@router.put("/settings", response_model=NotificationsOut)
def email_setting(data: EmailSettingIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    notification_service.set_email(db, user, data.email_notifications)
    return notification_service.inbox(db, user)
