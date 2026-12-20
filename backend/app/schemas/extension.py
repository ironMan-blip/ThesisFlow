from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field

from app.models.extension import MAX_EXTENSION_DAYS, ExtensionState
from app.models.milestone import Phase
from app.schemas.user import MAX_REASON_CHARS, MIN_REASON_CHARS, DeletionReasonIn

STATE_LABELS = {
    ExtensionState.supervisor: "Waiting for the supervisor",
    ExtensionState.coordinator: "Waiting for the coordinator",
    ExtensionState.approved: "Approved",
    ExtensionState.rejected: "Rejected",
    ExtensionState.lapsed: "Lapsed at the semester rollover",
}


class ExtensionIn(DeletionReasonIn):
    """A group's request: how many more days, and why (same reason rules as a deletion request)."""

    model_config = ConfigDict(extra="forbid")

    days: int = Field(ge=1, le=MAX_EXTENSION_DAYS)


class OpinionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supports: bool
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approve: bool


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
    supervisor_supports: bool | None
    supervisor_note: str
    decided_at: datetime | None
    new_due_at: datetime | None
    can_give_opinion: bool = False  # this supervisor, while it waits for them
    can_decide: bool = False  # the coordinator, once the supervisor has answered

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
