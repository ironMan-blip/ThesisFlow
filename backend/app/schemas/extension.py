from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field

from app.models.extension import MAX_EXTENSION_DAYS, ExtensionState
from app.models.milestone import Phase
from app.schemas.user import MAX_REASON_CHARS, MIN_REASON_CHARS, DeletionReasonIn

STATE_LABELS = {
    ExtensionState.supervisor: "Waiting for the supervisor",
    ExtensionState.approved: "Approved",
    ExtensionState.rejected: "Rejected",
    ExtensionState.lapsed: "Lapsed at the semester rollover",
}
MAX_NOTE_CHARS = 500


class ExtensionIn(DeletionReasonIn):
    """A group's request: how many more days, and why (same reason rules as a deletion request)."""

    model_config = ConfigDict(extra="forbid")

    days: int = Field(ge=1, le=MAX_EXTENSION_DAYS)


class DecisionIn(BaseModel):
    """The supervisor's final answer, with an optional note for the group."""

    model_config = ConfigDict(extra="forbid")

    approve: bool
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_NOTE_CHARS)] = ""


class ExtensionOut(BaseModel):
    id: int
    group_name: str | None
    thesis_code: str | None
    phase: Phase
    days: int
    reason: str
    requested_by: str | None  # the member's name; None once their account is gone
    created_at: datetime
    state: ExtensionState
    supervisor_name: str | None
    supervisor_note: str
    decided_at: datetime | None
    new_due_at: datetime | None
    can_decide: bool = False  # the group's supervisor, while it waits for them

    @computed_field
    @property
    def state_label(self) -> str:
        return STATE_LABELS[self.state]


class ExtensionsOut(BaseModel):
    requests: list[ExtensionOut]  # newest first
    can_ask: bool = False  # students only
    ask_block: str | None = None  # why a student can't ask right now
    max_days: int = MAX_EXTENSION_DAYS
    min_reason: int = MIN_REASON_CHARS
    max_reason: int = MAX_REASON_CHARS
    max_note: int = MAX_NOTE_CHARS
