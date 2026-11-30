from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_roles
from app.models.user import Role, User
from app.schemas.supervision import AllocationOut, CapacityOut, LimitIn, PlaceIn
from app.services import supervision_service

router = APIRouter(prefix="/api/supervision", tags=["supervision"])
faculty = require_roles(Role.faculty)
coordinator = require_roles(Role.coordinator)


# A supervisor's own limit and load
@router.get("/capacity", response_model=CapacityOut)
def capacity(user: User = Depends(faculty), db: Session = Depends(get_db)):
    return supervision_service.capacity(db, user)


# The coordinator: limits, the queue of groups nobody could take, and the log
@router.get("/allocation", response_model=AllocationOut)
def allocation(user: User = Depends(coordinator), db: Session = Depends(get_db)):
    return supervision_service.overview(db)


@router.put("/limit", response_model=AllocationOut)
def set_default_limit(data: LimitIn, user: User = Depends(coordinator), db: Session = Depends(get_db)):
    return supervision_service.set_default_limit(db, data.limit)


@router.delete("/limit", response_model=AllocationOut)
def clear_default_limit(user: User = Depends(coordinator), db: Session = Depends(get_db)):
    return supervision_service.clear_default_limit(db)


@router.put("/faculty/{supervisor_id}/limit", response_model=AllocationOut)
def set_limit(supervisor_id: int, data: LimitIn, user: User = Depends(coordinator), db: Session = Depends(get_db)):
    return supervision_service.set_limit(db, supervisor_id, data.limit)


@router.delete("/faculty/{supervisor_id}/limit", response_model=AllocationOut)
def clear_limit(supervisor_id: int, user: User = Depends(coordinator), db: Session = Depends(get_db)):
    return supervision_service.clear_limit(db, supervisor_id)


@router.post("/queue/{thesis_id}/place", response_model=AllocationOut)
def place(thesis_id: int, data: PlaceIn, user: User = Depends(coordinator), db: Session = Depends(get_db)):
    return supervision_service.place(db, user, thesis_id, data.supervisor_id)
