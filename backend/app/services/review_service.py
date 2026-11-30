"""Proposal review (F13): the supervisor decides on the latest version; reviewers comment by section, students reply."""
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.proposal import FeedbackComment, FeedbackThread, ProposalSection, ProposalVersion, ReviewStatus
from app.models.thesis import Thesis, ThesisStatus
from app.models.user import Role, User
from app.services import thesis_service


def _open_thesis(db: Session, user: User, version: ProposalVersion | None) -> Thesis:
    """The version's thesis, row-locked, if the user can see it and it is still active (archived theses are read-only)."""
    thesis = version and db.scalar(select(Thesis).where(Thesis.id == version.proposal.thesis_id).with_for_update())
    if thesis is None or not thesis_service.can_view(user, thesis):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Version not found")
    if user.role == Role.student and user.thesis_id != thesis.id:
        # can_view lets the student who sent the request read a group they left; writing needs current membership.
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You're no longer in this thesis group")
    if thesis.status != ThesisStatus.active:
        raise HTTPException(status.HTTP_409_CONFLICT, "This thesis is archived, so its review is closed")
    return thesis


def _require_latest(db: Session, version: ProposalVersion) -> None:
    # Under the thesis lock, which uploads also take, so a new version can't land between this check and the write.
    latest = db.scalar(select(func.max(ProposalVersion.version_no)).where(ProposalVersion.proposal_id == version.proposal_id))
    if version.version_no != latest:
        raise HTTPException(status.HTTP_409_CONFLICT, "A newer version was uploaded, so review that one instead")


def review(db: Session, user: User, version_id: int, decision: ReviewStatus, note: str | None) -> None:
    """The supervisor (not the co-supervisor) approves, asks for changes or rejects the latest version."""
    version = db.get(ProposalVersion, version_id)
    thesis = _open_thesis(db, user, version)
    if thesis.supervisor_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the supervisor decides on a proposal")
    _require_latest(db, version)
    version.review_status, version.review_note, version.reviewed_at = decision, note, datetime.now(timezone.utc)
    db.commit()


def open_thread(db: Session, user: User, version_id: int, section: ProposalSection, body: str) -> None:
    """A supervisor or joined co-supervisor comments on one section of the latest version."""
    version = db.get(ProposalVersion, version_id)
    _open_thesis(db, user, version)  # can_view limits faculty to their own theses
    _require_latest(db, version)
    db.add(FeedbackThread(version_id=version.id, section=section, comments=[FeedbackComment(author_id=user.id, body=body)]))
    db.commit()


def _thread(db: Session, user: User, thread_id: int) -> FeedbackThread:
    thread = db.get(FeedbackThread, thread_id)
    if thread is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comment not found")
    _open_thesis(db, user, thread.version)
    return thread


def reply(db: Session, user: User, thread_id: int, body: str) -> None:
    """Any group member or reviewer replies to an open thread, on any version."""
    thread = _thread(db, user, thread_id)
    if thread.resolved:
        raise HTTPException(status.HTTP_409_CONFLICT, "This comment is resolved, so it takes no more replies")
    db.add(FeedbackComment(thread_id=thread.id, author_id=user.id, body=body))
    db.commit()


def resolve(db: Session, user: User, thread_id: int) -> None:
    thread = _thread(db, user, thread_id)
    thread.resolved = True
    db.commit()
