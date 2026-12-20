from datetime import datetime

from typing import Literal

from pydantic import BaseModel, ConfigDict, computed_field, field_validator, model_validator

from app.config import settings
from app.models.milestone import Phase
from app.models.proposal import ProposalSection, ReviewStatus
from app.models.thesis import TITLE_CHANGE_WINDOW
from app.text import plain

MAX_TITLE_CHARS = 255
MAX_ABSTRACT_CHARS = 5000
MAX_FEEDBACK_CHARS = 2000

SECTION_LABELS = {
    ProposalSection.general: "General",
    ProposalSection.abstract: "Abstract",
    ProposalSection.problem_statement: "Problem statement",
    ProposalSection.objectives: "Objectives",
    ProposalSection.methodology: "Methodology",
    ProposalSection.timeline: "Timeline",
    ProposalSection.references: "References",
}
REVIEW_STATUS_LABELS = {
    ReviewStatus.pending: "Awaiting review",
    ReviewStatus.approved: "Approved",
    ReviewStatus.changes_requested: "Changes requested",
    ReviewStatus.rejected: "Rejected",
}
TITLE_CHANGE_LABELS = {
    "pending": "Waiting for your supervisor",
    "approved": "Approved",
    "rejected": "Rejected by your supervisor",
    "expired": "Expired: not accepted in time",
}
# What the supervisor may decide (ReviewIn refuses pending), in the order the form offers them.
DECISION_LABELS = {
    ReviewStatus.approved: "Approve",
    ReviewStatus.changes_requested: "Ask for changes",
    ReviewStatus.rejected: "Reject",
}


def _feedback_text(v: str) -> str:
    v = plain(v.replace("\r\n", "\n")).strip()
    # strip() keeps zero-width and control characters, so "​" alone would post a blank-looking comment.
    if not any(c.isprintable() and not c.isspace() for c in v):
        raise ValueError("can't be empty")
    if not all(c.isprintable() or c in "‌‍\n\t" for c in v):
        raise ValueError("must not contain hidden or control characters")
    if len(v) > MAX_FEEDBACK_CHARS:
        raise ValueError(f"must be at most {MAX_FEEDBACK_CHARS} characters")
    return v


class FeedbackCommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    body: str
    created_at: datetime
    author_name: str | None  # None once the author's account is deleted
    author_is_student: bool


class FeedbackThreadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    section: ProposalSection
    resolved: bool
    created_at: datetime
    comments: list[FeedbackCommentOut]  # oldest first; the first is the reviewer's comment
    # What the viewer may do, set by review_service.mark (False where it isn't run).
    can_reply: bool = False
    can_resolve: bool = False

    @computed_field
    @property
    def section_label(self) -> str:
        return SECTION_LABELS[self.section]


class ReviewIn(BaseModel):
    status: ReviewStatus
    note: str | None = None  # required to ask for changes or reject

    @field_validator("note")
    @classmethod
    def _note(cls, v: str | None) -> str | None:
        return _feedback_text(v) if v is not None and v.strip() else None

    @model_validator(mode="after")
    def _note_needed(self):
        if self.status == ReviewStatus.pending:
            raise ValueError("Choose approve, ask for changes or reject")
        if self.status != ReviewStatus.approved and self.note is None:
            raise ValueError("Say what must change, or why it is rejected")
        return self


class ThreadIn(BaseModel):
    section: ProposalSection
    body: str

    @field_validator("body")
    @classmethod
    def _body(cls, v: str) -> str:
        return _feedback_text(v)


class CommentIn(BaseModel):
    body: str

    @field_validator("body")
    @classmethod
    def _body(cls, v: str) -> str:
        return _feedback_text(v)


class ProposalVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    version_no: int
    phase: Phase
    title: str
    abstract: str
    original_filename: str
    size_bytes: int
    created_at: datetime
    is_latest: bool = False  # set by mark_versions
    # Set by mark_versions: differs from the version before it, i.e. the first upload after an approved title change.
    title_changed: bool = False
    abstract_changed: bool = False
    review_status: ReviewStatus
    review_note: str | None
    reviewed_at: datetime | None
    threads: list[FeedbackThreadOut]
    # What the viewer may do, set by review_service.mark (False where it isn't run).
    can_comment: bool = False  # open a thread on a section
    can_decide: bool = False  # approve, ask for changes or reject

    @computed_field
    @property
    def review_status_label(self) -> str:
        return REVIEW_STATUS_LABELS[self.review_status]

    @computed_field
    @property
    def size_label(self) -> str:
        return f"{max(1, round(self.size_bytes / 1024))} KB"

    @computed_field
    @property
    def download_path(self) -> str:
        # Relative to /api, as the frontend client expects.
        return f"/proposals/versions/{self.id}/file"


class OptionOut(BaseModel):
    value: str
    label: str


def mark_versions(versions: list[ProposalVersionOut]) -> None:
    """versions: newest first. Older versions keep the title and abstract they were uploaded with."""
    if versions:
        versions[0].is_latest = True
    for newer, older in zip(versions, versions[1:]):
        newer.title_changed, newer.abstract_changed = newer.title != older.title, newer.abstract != older.abstract


class TitleChangeIn(BaseModel):
    title: str
    abstract: str  # both checked like an upload's (proposal_service._clean)


class TitleChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    abstract: str
    created_at: datetime
    expires_at: datetime  # the supervisor must accept before this
    status: Literal["pending", "approved", "rejected", "expired"]

    @computed_field
    @property
    def status_label(self) -> str:
        return TITLE_CHANGE_LABELS[self.status]


class ProposalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    versions: list[ProposalVersionOut]  # newest first, all under one thesis ID
    thesis_code: str | None  # None until the supervisor accepts the thesis group
    phase: Phase | None  # the student's current phase; uploads always go to it
    upload_block: str | None = None  # why uploading is closed right now; None means open
    # In grace with nothing submitted: the account freezes at this time unless they upload.
    freeze_at: datetime | None = None
    max_upload_mb: int = settings.max_upload_mb
    max_title_chars: int = MAX_TITLE_CHARS
    max_abstract_chars: int = MAX_ABSTRACT_CHARS
    # The thesis's title and abstract: set by the first upload, and every later upload must match them.
    title: str | None = None
    abstract: str | None = None
    title_change: TitleChangeOut | None = None  # the latest change request, if any
    can_request_title_change: bool = False  # the one approved change isn't used and no request is waiting
    title_change_block: str | None = None  # why a change can't be requested now; None when it can (or no thesis)
    title_change_days: int = TITLE_CHANGE_WINDOW.days

    @model_validator(mode="after")
    def _mark_versions(self):
        mark_versions(self.versions)
        return self
