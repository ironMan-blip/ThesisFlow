import enum
from datetime import date, datetime, timezone

from sqlalchemy import Date, DateTime, Enum, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

MAX_AMOUNT = 10_000_000  # one expense, whole taka
MAX_CAP = 100_000_000  # the budget cap, whole taka
MAX_RECEIPT_MB = 5
WARN_PERCENT = 80  # a group is warned from this share of the cap
MIN_DATE = date(2000, 1, 1)  # an expense can't be older than this


class ExpenseCategory(str, enum.Enum):
    gpu_cloud = "gpu_cloud"
    dataset = "dataset"
    hardware = "hardware"
    printing = "printing"
    other = "other"


CATEGORY_LABELS = {
    ExpenseCategory.gpu_cloud: "GPU or cloud time",
    ExpenseCategory.dataset: "Dataset",
    ExpenseCategory.hardware: "Hardware",
    ExpenseCategory.printing: "Printing",
    ExpenseCategory.other: "Other",
}


class ExpenseStatus(str, enum.Enum):
    pending = "pending"  # waiting for the supervisor
    approved = "approved"
    rejected = "rejected"


class Expense(Base):
    """One thesis cost of a thesis group (F7), in whole taka. A pending or approved expense counts toward the budget cap;
    a rejected one does not. The receipt (optional) is a file under uploads/receipts."""

    __tablename__ = "expenses"

    id: Mapped[int] = mapped_column(primary_key=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    # Null once that account is deleted; the expense itself is kept, like proposal versions and meetings.
    submitted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    category: Mapped[ExpenseCategory] = mapped_column(Enum(ExpenseCategory, name="expense_category"))
    description: Mapped[str] = mapped_column(String(200))
    amount: Mapped[int] = mapped_column(Integer)
    spent_on: Mapped[date] = mapped_column(Date)  # a Dhaka date; never in the future
    status: Mapped[ExpenseStatus] = mapped_column(Enum(ExpenseStatus, name="expense_status"), default=ExpenseStatus.pending)
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str] = mapped_column(String(300), default="", server_default="")  # required when rejecting
    receipt_name: Mapped[str | None] = mapped_column(String(255))  # the name it was uploaded with
    receipt_stored: Mapped[str | None] = mapped_column(String(64))  # the file's name on disk
    receipt_type: Mapped[str | None] = mapped_column(String(40))  # application/pdf, image/png or image/jpeg
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), server_default=func.now()
    )

    thesis = relationship("Thesis")
    submitted_by = relationship("User", foreign_keys=[submitted_by_id])
    decided_by = relationship("User", foreign_keys=[decided_by_id])


class Budget(Base):
    """The coordinator's budget cap in whole taka. At most one row; every thesis group gets this cap."""

    __tablename__ = "budgets"

    id: Mapped[int] = mapped_column(primary_key=True)
    cap: Mapped[int] = mapped_column(Integer)
