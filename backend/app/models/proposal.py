import enum
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint, false, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.milestone import Phase
from app.models.thesis import Thesis


class ReviewStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    changes_requested = "changes_requested"
    rejected = "rejected"


class ProposalSection(str, enum.Enum):
    general = "general"
    abstract = "abstract"
    problem_statement = "problem_statement"
    objectives = "objectives"
    methodology = "methodology"
    timeline = "timeline"
    references = "references"


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Proposal(Base):
    """A thesis group's proposal: one per thesis, made on its first upload. Holds every version."""

    __tablename__ = "proposals"

    id: Mapped[int] = mapped_column(primary_key=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, server_default=func.now()
    )

    thesis: Mapped[Thesis] = relationship(back_populates="proposal")
    versions = relationship(
        "ProposalVersion", back_populates="proposal", order_by="ProposalVersion.version_no.desc()"
    )


class ProposalVersion(Base):
    """One upload of a proposal. Every upload is a new version; versions are never changed or deleted."""

    __tablename__ = "proposal_versions"
    __table_args__ = (UniqueConstraint("proposal_id", "version_no"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id", ondelete="CASCADE"))
    version_no: Mapped[int] = mapped_column(Integer)
    # Which deadline (F12) this upload is submitted for.
    phase: Mapped[Phase] = mapped_column(Enum(Phase, name="phase"), server_default=Phase.P1.value)
    title: Mapped[str] = mapped_column(String(255))
    abstract: Mapped[str] = mapped_column(Text)
    original_filename: Mapped[str] = mapped_column(String(255))
    stored_filename: Mapped[str] = mapped_column(String(64), unique=True)
    size_bytes: Mapped[int] = mapped_column(Integer)
    # Null once the uploader's account is deleted; the version itself is kept.
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # App clock, not the database's: it is compared with phase_started_at, also set by the app.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, server_default=func.now()
    )

    # The supervisor's decision on this version (F13). A new upload starts pending; older versions keep theirs.
    review_status: Mapped[ReviewStatus] = mapped_column(
        Enum(ReviewStatus, name="review_status"), default=ReviewStatus.pending, server_default=ReviewStatus.pending.value
    )
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    proposal: Mapped[Proposal] = relationship(back_populates="versions")
    # selectin: every version is shown with its threads, comments and authors, so load each level in one query.
    threads = relationship(
        "FeedbackThread", back_populates="version", order_by="FeedbackThread.id", passive_deletes=True, lazy="selectin"
    )


class FeedbackThread(Base):
    """A reviewer's comment on one section of a proposal version, and the replies under it (F13)."""

    __tablename__ = "feedback_threads"

    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("proposal_versions.id", ondelete="CASCADE"), index=True)
    section: Mapped[ProposalSection] = mapped_column(Enum(ProposalSection, name="proposal_section"))
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, server_default=func.now())

    version = relationship("ProposalVersion", back_populates="threads")
    comments = relationship(
        "FeedbackComment", back_populates="thread", order_by="FeedbackComment.id", passive_deletes=True, lazy="selectin"
    )


class FeedbackComment(Base):
    """One message in a feedback thread: the opening comment or a reply."""

    __tablename__ = "feedback_comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    thread_id: Mapped[int] = mapped_column(ForeignKey("feedback_threads.id", ondelete="CASCADE"), index=True)
    # Null once the author's account is deleted; the comment is kept.
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, server_default=func.now())

    thread = relationship("FeedbackThread", back_populates="comments")
    author = relationship("User", lazy="selectin")

    @property
    def author_name(self) -> str | None:
        return self.author.full_name if self.author else None

    @property
    def author_is_student(self) -> bool:
        return self.author is not None and self.author.role.value == "student"
