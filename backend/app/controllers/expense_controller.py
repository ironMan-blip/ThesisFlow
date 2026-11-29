from datetime import date

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, require_roles
from app.models.expense import MAX_AMOUNT, ExpenseCategory
from app.models.user import Role, User
from app.schemas.expense import BudgetOut, CapIn, ExpenseListOut, ExpenseOut, RejectIn
from app.services import expense_service

router = APIRouter(prefix="/api/expenses", tags=["expenses"])
student = require_roles(Role.student)
faculty = require_roles(Role.faculty)
coordinator = require_roles(Role.coordinator)


def _csv(name_and_text: tuple[str, str]) -> Response:
    name, text = name_and_text
    return Response(text, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# The coordinator's budget cap
@router.get("/budget", response_model=BudgetOut)
def get_budget(user: User = Depends(coordinator), db: Session = Depends(get_db)):
    return expense_service.get_budget(db)


@router.put("/budget", response_model=BudgetOut)
def set_budget(data: CapIn, user: User = Depends(coordinator), db: Session = Depends(get_db)):
    return expense_service.set_budget(db, data.cap)


@router.delete("/budget", response_model=BudgetOut)
def clear_budget(user: User = Depends(coordinator), db: Session = Depends(get_db)):
    return expense_service.clear_budget(db)


# A student's own group
@router.get("/mine", response_model=ExpenseListOut)
def mine(user: User = Depends(student), db: Session = Depends(get_db)):
    return expense_service.mine(db, user)


@router.get("/mine/export")
def export_mine(user: User = Depends(student), db: Session = Depends(get_db)):
    return _csv(expense_service.export_mine(db, user))


@router.post("/mine", response_model=ExpenseListOut, status_code=status.HTTP_201_CREATED)
def create(
    category: ExpenseCategory = Form(...),
    description: str = Form(...),
    amount: int = Form(..., gt=0, le=MAX_AMOUNT),
    spent_on: date = Form(...),
    receipt: UploadFile | None = File(None),
    user: User = Depends(student),
    db: Session = Depends(get_db),
):
    return expense_service.create(db, user, category, description, amount, spent_on, receipt)


@router.put("/mine/{expense_id}", response_model=ExpenseListOut)
def update(
    expense_id: int,
    category: ExpenseCategory = Form(...),
    description: str = Form(...),
    amount: int = Form(..., gt=0, le=MAX_AMOUNT),
    spent_on: date = Form(...),
    receipt: UploadFile | None = File(None),  # leave out to keep the current receipt
    user: User = Depends(student),
    db: Session = Depends(get_db),
):
    return expense_service.update(db, user, expense_id, category, description, amount, spent_on, receipt)


@router.delete("/mine/{expense_id}", response_model=ExpenseListOut)
def delete(expense_id: int, user: User = Depends(student), db: Session = Depends(get_db)):
    return expense_service.delete(db, user, expense_id)


# A thesis's expenses: its student members, supervisor and joined co-supervisor (everyone else, the coordinator too, gets 404)
@router.get("/thesis/{thesis_id}", response_model=ExpenseListOut)
def for_thesis(thesis_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return expense_service.for_thesis(db, user, thesis_id)


@router.get("/thesis/{thesis_id}/export")
def export_thesis(thesis_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _csv(expense_service.export_thesis(db, user, thesis_id))


# The thesis's supervisor decides
@router.post("/{expense_id}/approve", response_model=ExpenseOut)
def approve(expense_id: int, user: User = Depends(faculty), db: Session = Depends(get_db)):
    return expense_service.decide(db, user, expense_id, approve=True)


@router.post("/{expense_id}/reject", response_model=ExpenseOut)
def reject(expense_id: int, data: RejectIn, user: User = Depends(faculty), db: Session = Depends(get_db)):
    return expense_service.decide(db, user, expense_id, approve=False, note=data.note)


@router.get("/{expense_id}/receipt")
def receipt(expense_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    path, filename, content_type = expense_service.receipt_file(db, user, expense_id)
    return FileResponse(path, media_type=content_type, filename=filename)
