from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, field_validator

from app.schemas.thesis import PersonOut, ThesisOut

MAX_HOURS = 100  # a week has 168 hours; more than this is a typo
HOURS_STEP = 0.5
MAX_DESCRIPTION_CHARS = 2000
QUIET_WEEKS = 2  # a member with this many whole weeks missing is flagged as quiet


def _description(v: str) -> str:
    v = v.strip()
    if not v:
        raise ValueError("can't be empty")
    if len(v) > MAX_DESCRIPTION_CHARS:
        raise ValueError(f"must be at most {MAX_DESCRIPTION_CHARS} characters")
    return v


def _hours(v: float) -> float:
    if not 0 < v <= MAX_HOURS:
        raise ValueError(f"must be more than 0 and at most {MAX_HOURS}")
    if (v / HOURS_STEP) % 1 != 0:
        raise ValueError(f"must be a multiple of {HOURS_STEP}")
    return v


class WorkLogUpdate(BaseModel):
    hours: float
    description: str

    @field_validator("hours")
    @classmethod
    def _check_hours(cls, v: float) -> float:
        return _hours(v)

    @field_validator("description")
    @classmethod
    def _check_description(cls, v: str) -> str:
        return _description(v)


class WorkLogIn(WorkLogUpdate):
    # Any day inside the week; the server turns it into that week's first day.
    week_of: date


class WorkLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    thesis_id: int
    student: PersonOut | None  # None once that account is deleted
    week_start: date
    week_end: date
    hours: float
    description: str
    created_at: datetime
    updated_at: datetime
    can_edit: bool = False  # the member's own entry, while the thesis is active


class MemberOut(BaseModel):
    student: PersonOut
    total_hours: float
    weeks_logged: int
    last_logged_week: date | None
    missed_weeks: int  # whole weeks since the last log with nothing logged (the running week doesn't count)
    quiet: bool
    quiet_note: str | None


class QuietOut(BaseModel):
    """One flagged member, for the supervisor's overview."""

    thesis_id: int
    thesis_code: str | None
    student: PersonOut
    missed_weeks: int
    last_logged_week: date | None
    quiet_note: str


class WorkLogListOut(BaseModel):
    thesis: ThesisOut | None  # None for a student who has no active thesis group yet
    members: list[MemberOut]
    logs: list[WorkLogOut]  # newest week first
    can_log: bool  # the signed-in student can add an entry right now
    log_block: str | None = None  # why they can't; None means they can (or aren't allowed to anyway)
    missing_weeks: list[date] = []  # students only: weeks they can still log, newest first
    current_week_start: date | None = None
    # Input limits for the form, same values the request schemas enforce.
    max_hours: float = MAX_HOURS
    hours_step: float = HOURS_STEP
    max_description_chars: int = MAX_DESCRIPTION_CHARS
    quiet_weeks: int = QUIET_WEEKS
