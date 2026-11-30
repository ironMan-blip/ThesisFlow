from datetime import datetime

from pydantic import BaseModel, Field

from app.models.supervision import MAX_LIMIT, REPLY_DAYS
from app.schemas.thesis import ChoiceOut, PersonOut


class LimitIn(BaseModel):
    limit: int = Field(gt=0, le=MAX_LIMIT)  # groups; whole numbers only


class PlaceIn(BaseModel):
    supervisor_id: int


class CapacityOut(BaseModel):
    """A supervisor's own numbers, shown on their Theses page."""

    limit: int | None  # None = no limit applies to them
    load: int  # groups they supervise now (formed or active)
    free: int | None
    full: bool
    asked: int  # groups waiting for their answer
    reply_days: int = REPLY_DAYS


class SupervisorLoadOut(PersonOut):
    load: int
    limit: int | None  # the one that applies: their own, else the default
    has_override: bool
    full: bool
    asked: int


class QueuedGroupOut(BaseModel):
    thesis_id: int
    group_name: str | None
    members: list[PersonOut]
    requested_at: datetime
    choices: list[ChoiceOut]


class EventOut(BaseModel):
    id: int
    created_at: datetime
    event: str
    group_name: str
    supervisor: PersonOut | None
    actor: PersonOut | None
    detail: str


class AllocationOut(BaseModel):
    default_limit: int | None
    max_limit: int = MAX_LIMIT
    reply_days: int = REPLY_DAYS
    supervisors: list[SupervisorLoadOut]
    queue: list[QueuedGroupOut]  # oldest first
    log: list[EventOut]  # newest first, the last 100
