"""Expenses (F7): a thesis group logs its costs with an optional receipt, the coordinator sets one budget cap, and the
thesis's supervisor approves or rejects each expense.

Who can do what: a member of the group adds, edits and deletes expenses, only while the thesis is active (registered
for P1) and only while an expense is pending. The supervisor decides (a joined co-supervisor can read, not decide); a
rejection needs a reason, and a decision is final. The coordinator sets the cap and never sees a thesis's expenses.
Everyone else gets 404, as if the thesis did not exist. Changes take the thesis row lock first, like proposals.

Money: whole taka. Pending and approved expenses count toward the cap ("committed"); a rejected one frees its
amount. An expense that would pass the cap is refused, and the group is warned from WARN_PERCENT of it.
Receipts (PDF, PNG or JPG, MAX_RECEIPT_MB) are virus-scanned and PDFs checked like proposals, then kept on disk.
"""

import csv
import io
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import NamedTuple

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.models.expense import (
    CATEGORY_LABELS,
    MAX_RECEIPT_MB,
    MIN_DATE,
    WARN_PERCENT,
    Budget,
    Expense,
    ExpenseCategory,
    ExpenseStatus,
)
from app.models.thesis import Thesis, ThesisStatus
from app.models.user import Role, User
from app.schemas.expense import BudgetOut, BudgetSummary, CategoryTotal, ExpenseListOut, ExpenseOut
from app.schemas.milestone import DHAKA
from app.schemas.thesis import PersonOut, ThesisOut
from app import uploads
from app.services import notification_service, thesis_service

CHUNK = 1024 * 1024
# The first bytes of each allowed receipt type. The type comes from the bytes, never from what the browser says.
RECEIPT_TYPES = (
    (b"%PDF-", "application/pdf", ".pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
)
MAX_DESCRIPTION = 200

_NO_THESIS = "Form a thesis group first: choose a supervisor on the Thesis page"
_STUDENT_BLOCKS = {
    ThesisStatus.pending: "Your supervisor has not accepted your thesis group yet",
    ThesisStatus.formed: "Register your group for P1 on the Thesis page first, then log your expenses",
    ThesisStatus.completed: "This thesis is completed, so its expenses are read-only",
    ThesisStatus.dropped: "This thesis is archived, so its expenses are read-only",
}
_FACULTY_BLOCKS = {
    ThesisStatus.formed: "This group has not registered for P1 yet, so it has no expenses",
    ThesisStatus.completed: _STUDENT_BLOCKS[ThesisStatus.completed],
    ThesisStatus.dropped: _STUDENT_BLOCKS[ThesisStatus.dropped],
}


class Stored(NamedTuple):
    file: str  # name on disk
    content_type: str
    name: str  # the name it was uploaded with


def _missing(what: str = "expense") -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"No {what} with that id")


def _upload_dir() -> Path:
    path = Path(settings.upload_dir) / "receipts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _block(thesis: Thesis | None, student: bool) -> str | None:
    """Why expenses can't be added or decided on this thesis now (None means they can)."""
    if student:
        return _NO_THESIS if thesis is None else _STUDENT_BLOCKS.get(thesis.status)
    return _FACULTY_BLOCKS.get(thesis.status) if thesis else None


# ---- budget maths -------------------------------------------------------------------------------------------


def _cap(db: Session) -> int | None:
    return db.scalar(select(Budget.cap).order_by(Budget.id).limit(1))


def _totals(db: Session, thesis_id: int) -> dict:
    """Approved and pending taka of a thesis, in total and per category. Rejected expenses are left out."""
    totals: dict = {"approved": 0, "pending": 0, "categories": {}}
    query = (
        select(Expense.status, Expense.category, func.sum(Expense.amount))
        .where(Expense.thesis_id == thesis_id, Expense.status != ExpenseStatus.rejected)
        .group_by(Expense.status, Expense.category)
    )
    for state, category, total in db.execute(query):
        totals[state.value] += int(total)
        totals["categories"].setdefault(category, {"approved": 0, "pending": 0})[state.value] += int(total)
    return totals


def _summary(db: Session, thesis_id: int) -> BudgetSummary:
    cap, t = _cap(db), _totals(db, thesis_id)
    committed = t["approved"] + t["pending"]
    state, percent, remaining, warning = "no_cap", None, None, None
    if cap is not None:
        percent = committed * 100 // cap
        remaining = max(0, cap - committed)
        if committed > cap:
            state, warning = "over", f"Over budget: {committed:,} of {cap:,} BDT is committed."
        elif committed * 100 >= cap * WARN_PERCENT:
            state, warning = "near", f"Budget warning: {committed:,} of {cap:,} BDT is committed ({percent}%)."
        else:
            state = "ok"
    return BudgetSummary(
        cap=cap,
        approved=t["approved"],
        pending=t["pending"],
        committed=committed,
        remaining=remaining,
        percent_used=percent,
        status=state,
        warning=warning,
        by_category=[
            CategoryTotal(category=c, label=CATEGORY_LABELS[c], **t["categories"][c])
            for c in ExpenseCategory
            if c in t["categories"]
        ],
    )


def _check_budget(db: Session, thesis_id: int, amount: int, replacing: int = 0) -> None:
    """Refuse an expense that would take the group past the cap. `replacing` is the old amount of an edited expense."""
    cap = _cap(db)
    if cap is None:
        return
    t = _totals(db, thesis_id)
    already = t["approved"] + t["pending"] - replacing
    if already + amount > cap:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This expense would take your group over the budget of {cap:,} BDT ({already:,} already committed)",
        )


# ---- reading ------------------------------------------------------------------------------------------------


def _out(e: Expense, *, can_change: bool, can_decide: bool) -> ExpenseOut:
    person = lambda u: u and PersonOut.model_validate(u)
    return ExpenseOut(
        id=e.id,
        category=e.category,
        category_label=CATEGORY_LABELS[e.category],
        description=e.description,
        amount=e.amount,
        spent_on=e.spent_on,
        status=e.status,
        submitted_by=person(e.submitted_by),
        decided_by=person(e.decided_by),
        decided_at=e.decided_at,
        decision_note=e.decision_note,
        has_receipt=e.receipt_stored is not None,
        receipt_name=e.receipt_name,
        created_at=e.created_at,
        can_edit=can_change,
        can_delete=can_change,
        can_decide=can_decide,
    )


def _rows(db: Session, thesis_id: int) -> list[Expense]:
    return list(
        db.scalars(
            select(Expense)
            .where(Expense.thesis_id == thesis_id)
            .options(selectinload(Expense.submitted_by), selectinload(Expense.decided_by))
            .order_by(Expense.spent_on.desc(), Expense.id.desc())
        )
    )


def _listing(db: Session, user: User, thesis: Thesis) -> ExpenseListOut:
    is_student = user.role == Role.student
    is_supervisor = user.role == Role.faculty and thesis.supervisor_id == user.id
    active = thesis.status == ThesisStatus.active
    return ExpenseListOut(
        thesis=ThesisOut.model_validate(thesis),
        expenses=[
            _out(
                e,
                can_change=is_student and active and e.status == ExpenseStatus.pending,
                can_decide=is_supervisor and active and e.status == ExpenseStatus.pending,
            )
            for e in _rows(db, thesis.id)
        ],
        budget=_summary(db, thesis.id),
        can_add=is_student and active,
        block=_block(thesis, is_student),
    )


def _visible(db: Session, user: User, thesis_id: int) -> Thesis:
    thesis = db.get(Thesis, thesis_id)
    # A pending group has no supervisor yet, so it has no expenses. The coordinator never sees a thesis.
    if thesis is None or thesis.status == ThesisStatus.pending or not thesis_service.can_view(user, thesis):
        raise _missing("thesis")
    return thesis


def mine(db: Session, user: User) -> ExpenseListOut:
    thesis = user.thesis
    if thesis is None or thesis.status == ThesisStatus.pending:
        return ExpenseListOut(thesis=None, expenses=[], budget=None, can_add=False, block=_block(thesis, True))
    return _listing(db, user, thesis)


def for_thesis(db: Session, user: User, thesis_id: int) -> ExpenseListOut:
    return _listing(db, user, _visible(db, user, thesis_id))


# ---- students: add, edit, delete ----------------------------------------------------------------------------


def _clean(description: str, spent_on: date) -> str:
    """Rules the form fields can't express. Returns the description without surrounding spaces."""
    description = description.strip()
    if not description or len(description) > MAX_DESCRIPTION:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"description: must be 1 to {MAX_DESCRIPTION} characters"
        )
    if spent_on > datetime.now(DHAKA).date():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "spent_on: can't be in the future")
    if spent_on < MIN_DATE:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"spent_on: can't be before {MIN_DATE}")
    return description


def _save_receipt(file: UploadFile) -> Stored:
    """Stream the upload to disk. Refuses other file types and big files; scans it, and checks a PDF like a proposal."""
    head = file.file.read(8)
    kind = next(((ct, ext) for sig, ct, ext in RECEIPT_TYPES if head.startswith(sig)), None)
    if kind is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "receipt: must be a PDF, PNG or JPG file")
    content_type, ext = kind
    stored = f"{uuid.uuid4().hex}{ext}"
    path = _upload_dir() / stored
    size, max_bytes = len(head), MAX_RECEIPT_MB * 1024 * 1024
    try:
        with path.open("wb") as out:
            out.write(head)
            while chunk := file.file.read(CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"The receipt is larger than {MAX_RECEIPT_MB} MB")
                out.write(chunk)
        uploads.scan(path)  # fails closed; before parsing, so pypdf never reads a known-bad file
        if content_type == "application/pdf":
            uploads.check_pdf(path)  # no scripts or auto-run actions; keeps only a clean rewrite
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    name = Path((file.filename or "").replace("\\", "/")).name[:255]
    # A leading dot (".pdf") would save as a hidden file.
    return Stored(stored, content_type, name if name.strip(". ") and not name.startswith(".") else f"receipt{ext}")


def _drop_file(name: str | None) -> None:
    if name:
        (_upload_dir() / name).unlink(missing_ok=True)


def _locked_thesis(db: Session, user: User) -> Thesis:
    """The student's thesis, row-locked, once it is known that expenses can change on it right now."""
    try:
        db.refresh(user)  # re-read: the group may have changed since the request began
    except InvalidRequestError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This account no longer exists") from None
    thesis = db.scalar(select(Thesis).where(Thesis.id == user.thesis_id).with_for_update()) if user.thesis_id else None
    if block := _block(thesis, True):
        raise HTTPException(status.HTTP_409_CONFLICT, block)
    return thesis


def _own(db: Session, user: User, expense_id: int) -> Expense:
    expense = db.get(Expense, expense_id)
    if expense is None or user.thesis_id is None or expense.thesis_id != user.thesis_id:
        raise _missing()
    return expense


def _reload_pending(db: Session, expense: Expense) -> None:
    """Under the thesis lock: a decision or a delete may have happened since the request began."""
    try:
        db.refresh(expense)
    except InvalidRequestError:
        raise _missing() from None
    if expense.status != ExpenseStatus.pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only an expense still waiting for a decision can be changed")


def create(
    db: Session, user: User, category: ExpenseCategory, description: str, amount: int, spent_on: date,
    receipt: UploadFile | None,
) -> ExpenseListOut:
    description = _clean(description, spent_on)
    if block := _block(user.thesis, True):  # before storing a file, so a blocked student can't make the server scan one
        raise HTTPException(status.HTTP_409_CONFLICT, block)
    stored = _save_receipt(receipt) if receipt is not None else None
    keep = False
    try:
        thesis = _locked_thesis(db, user)  # checked again under the lock
        _check_budget(db, thesis.id, amount)
        expense = Expense(
            thesis_id=thesis.id, submitted_by_id=user.id, category=category, description=description,
            amount=amount, spent_on=spent_on,
        )
        if stored:
            expense.receipt_stored, expense.receipt_type, expense.receipt_name = stored.file, stored.content_type, stored.name
        db.add(expense)
        notification_service.notify(
            db, [thesis.supervisor], "Expense to review",
            f"{user.full_name} logged Tk {amount} for {category.value.replace('_', ' ')}: {description}", "/expenses",
        )
        db.commit()
        keep = True
    finally:  # any error (the request's session is rolled back on close) must not leave the new file behind
        if stored and not keep:
            _drop_file(stored.file)
    return mine(db, user)


def update(
    db: Session, user: User, expense_id: int, category: ExpenseCategory, description: str, amount: int,
    spent_on: date, receipt: UploadFile | None,
) -> ExpenseListOut:
    description = _clean(description, spent_on)
    expense = _own(db, user, expense_id)
    stored = _save_receipt(receipt) if receipt is not None else None  # no file: the current receipt stays
    old_file, keep = None, False
    try:
        thesis = _locked_thesis(db, user)
        _reload_pending(db, expense)
        _check_budget(db, thesis.id, amount, replacing=expense.amount)
        expense.category, expense.description, expense.amount, expense.spent_on = category, description, amount, spent_on
        if stored:
            old_file = expense.receipt_stored
            expense.receipt_stored, expense.receipt_type, expense.receipt_name = stored.file, stored.content_type, stored.name
        db.commit()
        keep = True
    finally:
        if stored and not keep:
            _drop_file(stored.file)
    _drop_file(old_file)
    return mine(db, user)


def delete(db: Session, user: User, expense_id: int) -> ExpenseListOut:
    expense = _own(db, user, expense_id)
    _locked_thesis(db, user)
    _reload_pending(db, expense)
    file = expense.receipt_stored
    db.delete(expense)
    db.commit()
    _drop_file(file)
    return mine(db, user)


# ---- the supervisor -----------------------------------------------------------------------------------------


def decide(db: Session, user: User, expense_id: int, approve: bool, note: str = "") -> ExpenseOut:
    expense = db.get(Expense, expense_id)
    thesis = expense and db.scalar(select(Thesis).where(Thesis.id == expense.thesis_id).with_for_update())
    if thesis is None or not thesis_service.can_view(user, thesis):
        raise _missing()
    if thesis.supervisor_id != user.id:  # a joined co-supervisor can read but not decide
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the thesis's supervisor can decide expenses")
    if thesis.status != ThesisStatus.active:
        raise HTTPException(status.HTTP_409_CONFLICT, _FACULTY_BLOCKS.get(thesis.status, "This thesis has no expenses to decide"))
    try:
        db.refresh(expense)  # under the lock: the student may have deleted or edited it meanwhile
    except InvalidRequestError:
        raise _missing() from None
    if expense.status != ExpenseStatus.pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "This expense was already decided")
    expense.status = ExpenseStatus.approved if approve else ExpenseStatus.rejected
    expense.decided_by_id, expense.decided_at, expense.decision_note = user.id, datetime.now(timezone.utc), note
    verdict = "approved" if approve else "rejected"
    notification_service.notify(
        db, thesis.members, f"Expense {verdict}",
        f"{user.full_name} {verdict} Tk {expense.amount} for {expense.description}" + (f": {note}" if note else "."), "/expenses",
    )
    db.commit()
    db.refresh(expense)
    return _out(expense, can_change=False, can_decide=False)


# ---- receipts and export ------------------------------------------------------------------------------------


def receipt_file(db: Session, user: User, expense_id: int) -> tuple[Path, str, str]:
    """(path, download name, content type) for a receipt the user may see."""
    expense = db.get(Expense, expense_id)
    if expense is None or expense.receipt_stored is None or not thesis_service.can_view(user, expense.thesis):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Receipt not found")
    path = _upload_dir() / expense.receipt_stored
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File is missing on the server")
    return path, expense.receipt_name, expense.receipt_type


def _cell(value):
    # A spreadsheet runs text that starts with = + - @ as a formula; a leading ' makes it plain text.
    return f"'{value}" if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def export_csv(db: Session, thesis: Thesis) -> tuple[str, str]:
    """(file name, CSV text) with every expense of the thesis and the totals. Starts with a BOM so Excel reads UTF-8."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Date", "Category", "Description", "Amount (BDT)", "Status", "Submitted by", "Decided by", "Reviewer note"])
    for e in _rows(db, thesis.id):
        w.writerow([_cell(v) for v in (
            e.spent_on.isoformat(), CATEGORY_LABELS[e.category], e.description, e.amount, e.status.value,
            e.submitted_by.full_name if e.submitted_by else "", e.decided_by.full_name if e.decided_by else "", e.decision_note,
        )])
    s = _summary(db, thesis.id)
    w.writerow([])
    w.writerow(["Approved total", "", "", s.approved])
    w.writerow(["Waiting for approval", "", "", s.pending])
    w.writerow(["Budget cap", "", "", s.cap if s.cap is not None else "No cap"])
    return f"expenses-{thesis.code or thesis.id}.csv", "\ufeff" + out.getvalue()


def export_mine(db: Session, user: User) -> tuple[str, str]:
    thesis = user.thesis
    if thesis is None or thesis.status == ThesisStatus.pending:
        raise _missing("thesis")
    return export_csv(db, thesis)


def export_thesis(db: Session, user: User, thesis_id: int) -> tuple[str, str]:
    return export_csv(db, _visible(db, user, thesis_id))


# ---- the budget cap (coordinator) ---------------------------------------------------------------------------


def get_budget(db: Session) -> BudgetOut:
    return BudgetOut(cap=_cap(db))


def set_budget(db: Session, cap: int) -> BudgetOut:
    row = db.scalar(select(Budget).order_by(Budget.id).limit(1))
    if row is None:
        db.add(Budget(cap=cap))
    else:
        row.cap = cap
    db.commit()
    return get_budget(db)


def clear_budget(db: Session) -> BudgetOut:
    for row in db.scalars(select(Budget)):
        db.delete(row)
    db.commit()
    return get_budget(db)


def count_pending(db: Session, supervisor: User) -> int:
    """Waiting list in the bell: expenses waiting for their decision. Polled with the bell, so counted in SQL."""
    return db.scalar(
        select(func.count(Expense.id))
        .join(Thesis, Thesis.id == Expense.thesis_id)
        .where(
            Thesis.supervisor_id == supervisor.id,
            Thesis.status == ThesisStatus.active,
            Expense.status == ExpenseStatus.pending,
        )
    )
