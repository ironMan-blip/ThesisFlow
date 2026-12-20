from datetime import date, datetime, timedelta, timezone

from sqlalchemy import CheckConstraint, Date, DateTime, Float, ForeignKey, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class WorkLog(Base):
    """What one thesis member did in one week and for how many hours (F17). One row per member per week."""

    __tablename__ = "work_logs"
    # Also what stops a double click from logging the same week twice (work_log_service takes the thesis lock first).
    __table_args__ = (
        UniqueConstraint("thesis_id", "student_id", "week_start"),
        CheckConstraint("hours > 0 AND hours <= 100", name="ck_work_logs_hours"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    # Null once that account is deleted; the log itself is kept, like meetings and proposal versions.
    student_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # First day (Saturday, Dhaka) of the week this entry is for. See work_log_service.week_start.
    week_start: Mapped[date] = mapped_column(Date)
    hours: Mapped[float] = mapped_column(Float)
    description: Mapped[str] = mapped_column(Text)
    # App clock, not the database's, so tests and the service compare like with like.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )

    student = relationship("User", foreign_keys=[student_id])

    @property
    def week_end(self) -> date:
        # The week runs Saturday to Friday, like the project plan's weeks.
        return self.week_start + timedelta(days=6)
