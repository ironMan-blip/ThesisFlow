from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_roles
from app.models.user import Role, User
from app.schemas.recommendation import ProfileIn, ProfileOut, ResearchOut, SuggestionsOut, TopicIn
from app.services import recommendation_service, research_service

router = APIRouter(prefix="/api/recommendations", tags=["recommendations"])
finder = require_roles(Role.student, Role.coordinator)
faculty = require_roles(Role.faculty)
coordinator = require_roles(Role.coordinator)


# A group (or the coordinator placing one) describes a topic and gets supervisors with room, closest research first
@router.post("/supervisors", response_model=SuggestionsOut)
def suggest(data: TopicIn, user: User = Depends(finder), db: Session = Depends(get_db)):
    return recommendation_service.suggest(db, data.topic)


# A supervisor's own research profile
@router.get("/profile", response_model=ProfileOut)
def get_profile(user: User = Depends(faculty), db: Session = Depends(get_db)):
    return research_service.get_profile(db, user)


@router.put("/profile", response_model=ProfileOut)
def save_profile(data: ProfileIn, user: User = Depends(faculty), db: Session = Depends(get_db)):
    return research_service.save_profile(db, user, data)


# The coordinator sees whose research is on file, and can ask for it to be fetched again
@router.get("/research", response_model=ResearchOut)
def research(user: User = Depends(coordinator), db: Session = Depends(get_db)):
    return research_service.overview(db)


@router.post("/research/sync", response_model=ResearchOut)
def sync(user: User = Depends(coordinator), db: Session = Depends(get_db)):
    return research_service.request_sync(db)
