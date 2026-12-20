from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.milestone import Phase


class Rubric(Base):
    """The marking rubric of one phase (F18), made by the coordinator. At most one row per phase.

    `version` goes up every time the criteria really change, so panel grades (F20) can say which version they used.
    Rubrics outlive semesters: unlike deadlines, they are not cleared at the semester rollover.
    """

    __tablename__ = "rubrics"

    phase: Mapped[Phase] = mapped_column(Enum(Phase, name="phase"), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    # App clock, like proposal versions.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), server_default=func.now()
    )
    # Null once that account is deleted; the rubric itself is kept.
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    updated_by = relationship("User", foreign_keys=[updated_by_id])
    criteria = relationship(
        "RubricCriterion",
        back_populates="rubric",
        order_by="RubricCriterion.position",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class RubricCriterion(Base):
    """One thing the panel marks, and how much of the phase mark it is worth (percent)."""

    __tablename__ = "rubric_criteria"
    __table_args__ = (CheckConstraint("weight >= 1 AND weight <= 100", name="ck_rubric_criteria_weight"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    phase: Mapped[Phase] = mapped_column(Enum(Phase, name="phase"), ForeignKey("rubrics.phase", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)  # order on the mark sheet, from 0
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(String(500), default="", server_default="")
    weight: Mapped[int] = mapped_column(Integer)

    rubric: Mapped[Rubric] = relationship(back_populates="criteria")
