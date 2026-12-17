from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Notification(Base):
    """An in-app alert for one user (F14). Reminders carry a dedupe key, so each one is made once per user."""

    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("user_id", "dedupe_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    # The page it is about, e.g. "/review"; the bell opens it.
    link: Mapped[str | None] = mapped_column(String(100))
    dedupe_key: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user = relationship("User")
    email = relationship("EmailOutbox", back_populates="notification", uselist=False, passive_deletes=True)

    @property
    def read(self) -> bool:
        return self.read_at is not None


class EmailOutbox(Base):
    """The email copy of a notification, sent over SMTP by the background loop. One per notification, and marked
    sent under a row lock, so the same email is never sent twice. A few emails have no notification, because there is
    no account to hold one (a sign-up's verification code, or its rejection): those carry their own address and subject."""

    __tablename__ = "email_outbox"
    __table_args__ = (CheckConstraint("notification_id IS NOT NULL OR (to_email IS NOT NULL AND subject IS NOT NULL)", name="email_outbox_recipient_check"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    notification_id: Mapped[int | None] = mapped_column(ForeignKey("notifications.id", ondelete="CASCADE"), unique=True)
    to_email: Mapped[str | None] = mapped_column(String(255))
    to_name: Mapped[str | None] = mapped_column(String(200))
    subject: Mapped[str | None] = mapped_column(String(200))
    # Those without a notification may carry their own text (a verification code); always the app's words, never a user's.
    body: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A code's email: when the code stops working. Still unsent by then (servers down), it is dropped, never sent late.
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    notification: Mapped[Notification | None] = relationship(back_populates="email")
