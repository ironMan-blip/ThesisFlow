import enum
from datetime import datetime, timedelta, timezone

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

MAX_CHOICES = 3  # a group names up to this many supervisors, in order
REPLY_WINDOW = timedelta(days=3)  # a supervisor who doesn't answer in this time is skipped
REPLY_DAYS = REPLY_WINDOW // timedelta(days=1)
MAX_LIMIT = 50  # the most groups a supervisor can be limited to


class RequestState(str, enum.Enum):
    waiting = "waiting"  # a later choice, not asked yet
    asked = "asked"  # the supervisor being asked now (theses.supervisor_id)
    accepted = "accepted"
    declined = "declined"
    expired = "expired"  # no answer within REPLY_WINDOW
    skipped = "skipped"  # not asked: full or unavailable, or no longer needed (see note)


class SupervisorRequest(Base):
    """One of a group's ordered supervisor choices (F8). Exactly one is `asked` while the thesis is pending and not
    queued; when it is declined, expires or can't take the group, the next `waiting` choice is asked."""

    __tablename__ = "supervisor_requests"
    __table_args__ = (
        UniqueConstraint("thesis_id", "rank", name="uq_supervisor_requests_thesis_rank"),
        UniqueConstraint("thesis_id", "supervisor_id", name="uq_supervisor_requests_thesis_supervisor"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    # Null once that supervisor's account is deleted: the choice stays in the group's history, as "unavailable".
    supervisor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    rank: Mapped[int] = mapped_column(Integer)  # 1 = first choice
    state: Mapped[RequestState] = mapped_column(Enum(RequestState, name="request_state"), default=RequestState.waiting)
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str] = mapped_column(String(40), default="", server_default="")  # why it was skipped: full, unavailable, ...

    supervisor = relationship("User", foreign_keys=[supervisor_id])

    @property
    def reply_by(self) -> datetime | None:
        return self.asked_at + REPLY_WINDOW if self.state == RequestState.asked and self.asked_at else None


class FacultyProfile(Base):
    """What the app keeps about a faculty member beyond their account. F8: their own limit on supervised groups;
    F10 (supervisor suggestions) adds their research interests here."""

    __tablename__ = "faculty_profiles"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    max_groups: Mapped[int | None] = mapped_column(Integer)  # None = the default limit applies


class SupervisionSettings(Base):
    """The coordinator's default limit on groups per supervisor. At most one row; no row means no limit."""

    __tablename__ = "supervision_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    default_limit: Mapped[int] = mapped_column(Integer)


class AllocationEvent(Base):
    """The allocation log: every step a group's supervisor request takes, newest last. The group name is copied, so
    the log still reads right after the group cancels (the thesis row is deleted then)."""

    __tablename__ = "allocation_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    thesis_id: Mapped[int | None] = mapped_column(ForeignKey("theses.id", ondelete="SET NULL"), index=True)
    group_name: Mapped[str] = mapped_column(String(60), default="", server_default="")
    supervisor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))  # who acted, if a person did
    # requested, asked, declined, expired, skipped, accepted, queued, placed, cancelled
    event: Mapped[str] = mapped_column(String(20))
    detail: Mapped[str] = mapped_column(String(120), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), server_default=func.now()
    )

    supervisor = relationship("User", foreign_keys=[supervisor_id])
    actor = relationship("User", foreign_keys=[actor_id])
