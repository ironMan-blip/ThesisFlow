import enum
from datetime import date, datetime, timezone

from sqlalchemy import Date, DateTime, Enum, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class RunStatus(str, enum.Enum):
    queued = "queued"  # asked for, starts within a minute
    running = "running"
    ok = "ok"  # every group was checked
    partial = "partial"  # some groups could not be checked (outside services down); they are retried next time
    failed = "failed"  # none could be checked


class NoveltyRun(Base):
    """One check of newly published papers against every group's topic (F9): the weekly one, or one the coordinator asked for.
    The last `ok` run says where the next one's window starts."""

    __tablename__ = "novelty_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    trigger: Mapped[str] = mapped_column(String(10))  # weekly or manual
    status: Mapped[RunStatus] = mapped_column(Enum(RunStatus, name="novelty_run_status"), default=RunStatus.queued)
    requested_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    since: Mapped[date | None] = mapped_column(Date)  # papers published from this day on were searched
    theses_checked: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    papers_seen: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    alerts_created: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    detail: Mapped[str] = mapped_column(String(300), default="", server_default="")  # why groups could not be checked

    requested_by = relationship("User", foreign_keys=[requested_by_id])


class NoveltyAlert(Base):
    """A newly published paper that is close to a thesis group's topic. The paper's details are copied, so the alert needs
    nothing from the outside service later, and nothing from F3. One alert per paper per thesis."""

    __tablename__ = "novelty_alerts"
    __table_args__ = (UniqueConstraint("thesis_id", "source", "source_id", name="uq_novelty_alerts_paper"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("novelty_runs.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(20))  # openalex or arxiv
    source_id: Mapped[str] = mapped_column(String(255))
    title: Mapped[str] = mapped_column(String(500))
    authors: Mapped[str] = mapped_column(String(300), default="", server_default="")
    published_on: Mapped[date | None] = mapped_column(Date)
    url: Mapped[str] = mapped_column(String(500), default="", server_default="")  # plain http(s), or empty
    summary: Mapped[str] = mapped_column(String(800), default="", server_default="")
    similarity: Mapped[int] = mapped_column(Integer)  # 0 to 100
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), server_default=func.now()
    )
    # Read separately for the two sides, so one reading it doesn't clear the other's badge.
    student_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    supervisor_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
