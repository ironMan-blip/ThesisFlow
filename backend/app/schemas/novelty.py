from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.models.novelty import RunStatus
from app.schemas.thesis import PersonOut, ThesisOut

# Wording is the API's, like the other flags: the page only shows it.
LEVELS = (("very close", 60), ("close", 0))


class AlertOut(BaseModel):
    id: int
    source: str
    source_label: str  # OpenAlex or arXiv
    title: str
    authors: str
    published_on: date | None
    url: str  # empty when the source gave no plain http(s) link
    summary: str
    similarity: int  # 0 to 100
    level: Literal["very close", "close"]
    created_at: datetime
    unread: bool  # not yet read by the caller's side (students, or supervisors)


class AlertListOut(BaseModel):
    thesis: ThesisOut | None  # None for a student whose group has no accepted thesis
    alerts: list[AlertOut]  # newest first
    unread: int
    monitored: bool  # the group's topic is being watched
    block: str | None  # why it is not
    last_checked_at: datetime | None
    next_check_after: datetime | None
    threshold: int  # alerts start at this similarity
    interval_days: int


class RunOut(BaseModel):
    id: int
    trigger: str
    status: RunStatus
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    since: date | None
    theses_checked: int
    papers_seen: int
    alerts_created: int
    failures: int
    detail: str
    requested_by: PersonOut | None


class RunsOut(BaseModel):
    runs: list[RunOut]  # newest first, the last 10
    active: bool  # one is queued or running
    next_check_after: datetime | None
    threshold: int
    interval_days: int
