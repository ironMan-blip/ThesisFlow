from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.milestone import Phase
from app.schemas.thesis import PersonOut

REQUIRED_TOTAL = 100  # the weights of one rubric must add up to this
MAX_CRITERIA = 15
MAX_NAME_CHARS = 100
MAX_DESCRIPTION_CHARS = 500


class CriterionIn(BaseModel):
    name: str
    description: str = ""
    weight: int

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("can't be empty")
        if len(v) > MAX_NAME_CHARS:
            raise ValueError(f"must be at most {MAX_NAME_CHARS} characters")
        return v

    @field_validator("description")
    @classmethod
    def _description(cls, v: str) -> str:
        v = v.strip()
        if len(v) > MAX_DESCRIPTION_CHARS:
            raise ValueError(f"must be at most {MAX_DESCRIPTION_CHARS} characters")
        return v

    @field_validator("weight")
    @classmethod
    def _weight(cls, v: int) -> int:
        if not 1 <= v <= REQUIRED_TOTAL:
            raise ValueError(f"must be between 1 and {REQUIRED_TOTAL}")
        return v


class RubricIn(BaseModel):
    # The adding-up and duplicate-name rules need a readable message, so rubric_service checks them.
    criteria: list[CriterionIn] = Field(min_length=1, max_length=MAX_CRITERIA)


class CriterionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    weight: int


class RubricOut(BaseModel):
    phase: Phase
    is_set: bool  # False until the coordinator makes this phase's rubric
    version: int  # 0 while not set
    criteria: list[CriterionOut]
    total_weight: int
    updated_at: datetime | None
    updated_by: PersonOut | None  # None when not set, or once that account is deleted


class RubricListOut(BaseModel):
    rubrics: list[RubricOut]  # always P1, P2, P3, in that order
    can_edit: bool  # the coordinator
    required_total: int = REQUIRED_TOTAL
    max_criteria: int = MAX_CRITERIA
    max_name_chars: int = MAX_NAME_CHARS
    max_description_chars: int = MAX_DESCRIPTION_CHARS
