from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.expense import (
    CATEGORY_LABELS,
    MAX_AMOUNT,
    MAX_CAP,
    MAX_RECEIPT_MB,
    WARN_PERCENT,
    ExpenseCategory,
    ExpenseStatus,
)
from app.schemas.thesis import PersonOut, ThesisOut


class CapIn(BaseModel):
    cap: int = Field(gt=0, le=MAX_CAP)  # whole taka


class RejectIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)  # so a reason of only spaces is empty

    note: str = Field(min_length=1, max_length=300)  # a rejection always says why


class BudgetOut(BaseModel):
    cap: int | None  # None = no cap set
    max_cap: int = MAX_CAP


class CategoryOption(BaseModel):
    value: ExpenseCategory
    label: str


CATEGORY_OPTIONS = [CategoryOption(value=c, label=CATEGORY_LABELS[c]) for c in ExpenseCategory]


class CategoryTotal(BaseModel):
    category: ExpenseCategory
    label: str
    approved: int
    pending: int


class BudgetSummary(BaseModel):
    cap: int | None
    approved: int
    pending: int
    committed: int  # approved + pending: what counts toward the cap
    remaining: int | None
    percent_used: int | None
    status: Literal["no_cap", "ok", "near", "over"]
    warning: str | None  # ready-made text; the page only shows it
    warn_percent: int = WARN_PERCENT
    by_category: list[CategoryTotal]


class ExpenseOut(BaseModel):
    id: int
    category: ExpenseCategory
    category_label: str
    description: str
    amount: int
    spent_on: date
    status: ExpenseStatus
    submitted_by: PersonOut | None
    decided_by: PersonOut | None
    decided_at: datetime | None
    decision_note: str
    has_receipt: bool
    receipt_name: str | None
    created_at: datetime
    can_edit: bool  # the group's student, while it is pending
    can_delete: bool
    can_decide: bool  # the thesis's supervisor, while it is pending


class ExpenseListOut(BaseModel):
    thesis: ThesisOut | None  # None for a student without an accepted thesis group
    expenses: list[ExpenseOut]  # newest first
    budget: BudgetSummary | None
    can_add: bool
    block: str | None  # why expenses can't be added or decided now
    categories: list[CategoryOption] = CATEGORY_OPTIONS
    max_amount: int = MAX_AMOUNT
    max_receipt_mb: int = MAX_RECEIPT_MB
