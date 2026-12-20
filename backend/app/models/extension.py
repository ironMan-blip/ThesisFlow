import enum
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.milestone import Phase

MAX_EXTENSION_DAYS = 14  # an extension must end well inside the semester: the rollover waits for a running one


class ExtensionState(str, enum.Enum):
    supervisor = "supervisor"  # waiting for the supervisor's opinion
    coordinator = "coordinator"  # opinion given, waiting for the coordinator's decision
    approved = "approved"
    rejected = "rejected"
    lapsed = "lapsed"  # still open when the semester rolled over


OPEN = (ExtensionState.supervisor, ExtensionState.coordinator)


class ExtensionRequest(Base):
    """A group's request for more time on its phase deadline (F15): a member asks, the supervisor gives an opinion,
    the coordinator decides. Approval sets the group milestone's extended_due_at. One open request per group."""

    __tablename__ = "extension_requests"
    __table_args__ = (
        Index(
            "uq_extension_requests_open", "thesis_id", unique=True,
            postgresql_where=text("state IN ('supervisor', 'coordinator')"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    semester_id: Mapped[int] = mapped_column(ForeignKey("semesters.id", ondelete="CASCADE"))
    phase: Mapped[Phase] = mapped_column(Enum(Phase, name="phase"))
    requested_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    days: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    state: Mapped[ExtensionState] = mapped_column(
        Enum(ExtensionState, name="extension_state"), default=ExtensionState.supervisor
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), server_default=func.now()
    )
    supervisor_supports: Mapped[bool | None] = mapped_column(Boolean)  # None until the supervisor answers
    supervisor_note: Mapped[str] = mapped_column(String(500), default="", server_default="")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    new_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # set on approval

    thesis = relationship("Thesis")
    requested_by = relationship("User")
