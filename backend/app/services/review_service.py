"""Proposal review (F13): the supervisor decides on the latest version; reviewers comment by section, students reply."""
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import rate_limit
from app.models.proposal import FeedbackComment, FeedbackThread, ProposalSection, ProposalVersion, ReviewStatus
from app.models.thesis import Thesis, ThesisStatus
from app.models.user import Role, User
from app.schemas.proposal import SECTION_LABELS
from app.schemas.thesis import ReviewBoardOut, ThesisDetailOut
from app.services import notification_service, progress_service, thesis_service

DECIDED = {ReviewStatus.approved: "approved", ReviewStatus.changes_requested: "needs changes", ReviewStatus.rejected: "rejected"}


def _open_thesis(db: Session, user: User, version: ProposalVersion | None) -> Thesis:
    """The version's thesis, row-locked, if the user can see it and it is still active (archived theses are read-only)."""
    thesis = version and db.scalar(select(Thesis).where(Thesis.id == version.proposal.thesis_id).with_for_update())
    # can_view lets the student who sent the request read a group they left; writing needs current membership.
    # Same 404 as a stranger gets, so an ex-member can't probe which ids belong to the group they left.
    if thesis is None or not thesis_service.can_view(user, thesis) or (user.role == Role.student and user.thesis_id != thesis.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Version not found")
    if thesis.status != ThesisStatus.active:
        raise HTTPException(status.HTTP_409_CONFLICT, "This thesis is archived, so its review is closed")
    if progress_service.thesis_standing(db, thesis).frozen:
        raise HTTPException(status.HTTP_409_CONFLICT, "This group is frozen, so its review is closed")
    # Loaded before the lock: a decision made meanwhile (double-click, second tab) must be seen, not overwritten.
    db.refresh(version)
    return thesis


def _in_current_phase(thesis: Thesis, version: ProposalVersion) -> bool:
    # Same rule as progress_service.phase_uploads: last semester's P3 upload doesn't count for a deferred P3 either.
    return version.phase == thesis.phase and version.created_at >= thesis.phase_started_at


def review_state(db: Session, thesis: Thesis, s: progress_service.Standing | None = None) -> tuple[bool, int | None]:
    """(open, version id) for the pages. open: an active, unfrozen thesis, so open comments take replies. The version is
    the one a reviewer can decide on or comment on: the latest, if it was uploaded for the group's current phase.
    s: the group's standing, if the caller already has it (see progress_service.group_standing)."""
    if thesis.status != ThesisStatus.active or (s or progress_service.thesis_standing(db, thesis)).frozen:
        return False, None
    latest = thesis.versions[0] if thesis.versions else None
    return True, latest.id if latest is not None and _in_current_phase(thesis, latest) else None


def mark(db: Session, user: User, thesis: Thesis, row: ThesisDetailOut, s: progress_service.Standing | None = None) -> None:
    """Flags on row's versions and threads what the user may do, by the same rules the write calls below enforce."""
    open_, target = review_state(db, thesis, s)
    reviewer = user.role == Role.faculty  # callers pass only theses the user reviews or belongs to
    for v in row.versions:
        takes_review = open_ and v.id == target
        v.can_comment = reviewer and takes_review
        v.can_decide = takes_review and thesis.supervisor_id == user.id and v.review_status == ReviewStatus.pending
        for t in v.threads:
            t.can_reply = open_ and not t.resolved
            t.can_resolve = reviewer and t.can_reply


def board(db: Session, user: User) -> ReviewBoardOut:
    """Faculty: theses they supervise or co-supervise; a student: their own thesis. Only those with a version."""
    if user.role == Role.faculty:
        rows = thesis_service.list_theses(db, user)  # already marked
    elif user.thesis is not None:
        rows = [ThesisDetailOut.model_validate(user.thesis)]
        mark(db, user, user.thesis, rows[0])
    else:
        rows = []
    return ReviewBoardOut(reviewer=user.role == Role.faculty, theses=[r for r in rows if r.versions])


def _require_latest(db: Session, thesis: Thesis, version: ProposalVersion) -> None:
    # Under the thesis lock, which uploads also take, so a new version can't land between this check and the write.
    latest = db.scalar(select(func.max(ProposalVersion.version_no)).where(ProposalVersion.proposal_id == version.proposal_id))
    if version.version_no != latest:
        raise HTTPException(status.HTTP_409_CONFLICT, "A newer version was uploaded, so review that one instead")
    if not _in_current_phase(thesis, version):
        # The group moved on: a decision on the old phase's proposal would change a result already counted.
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This version is from an earlier phase, so its review is closed. Review the group's next upload"
        )


def review(db: Session, user: User, version_id: int, decision: ReviewStatus, note: str | None) -> None:
    """The supervisor (not the co-supervisor) approves, asks for changes or rejects the latest version."""
    version = db.get(ProposalVersion, version_id)
    thesis = _open_thesis(db, user, version)
    if thesis.supervisor_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the supervisor decides on a proposal")
    _require_latest(db, thesis, version)
    if version.review_status != ReviewStatus.pending:
        # Final once made, so the group can rely on it; a new upload takes a fresh decision.
        raise HTTPException(status.HTTP_409_CONFLICT, "This version is already decided. A new upload takes a new decision")
    version.review_status, version.review_note, version.reviewed_at = decision, note, datetime.now(timezone.utc)
    notification_service.notify(
        db, notification_service.thesis_people(thesis, user), f"Proposal v{version.version_no} {DECIDED[decision]}",
        f"{user.full_name}: {note}" if note else f"{user.full_name} approved version {version.version_no}.", "/review",
    )
    db.commit()


def _limit_comments(user: User) -> None:
    # Each comment emails everyone on the thesis, so a flood would use up the mail quota the sign-up codes need.
    minute, day = ("comment", str(user.id)), ("comment-day", str(user.id))
    retry = rate_limit.hit(minute, rate_limit.COMMENTS_PER_USER)
    if not retry and (retry := rate_limit.hit(day, rate_limit.COMMENTS_PER_USER_DAY, rate_limit.DAY_SECONDS)):
        rate_limit.unhit(minute)  # refused, so it doesn't count toward the minute either
    if retry:
        raise rate_limit.too_many(retry)


def open_thread(db: Session, user: User, version_id: int, section: ProposalSection, body: str) -> None:
    """A supervisor or joined co-supervisor comments on one section of the latest version."""
    _limit_comments(user)
    version = db.get(ProposalVersion, version_id)
    thesis = _open_thesis(db, user, version)  # can_view limits faculty to their own theses
    _require_latest(db, thesis, version)
    db.add(FeedbackThread(version_id=version.id, section=section, comments=[FeedbackComment(author_id=user.id, body=body)]))
    notification_service.notify(
        db, notification_service.thesis_people(thesis, user), f"New comment on {SECTION_LABELS[section]} (v{version.version_no})",
        f"{user.full_name}: {body}", "/review",
    )
    db.commit()


def _thread(db: Session, user: User, thread_id: int) -> tuple[FeedbackThread, Thesis]:
    thread = db.get(FeedbackThread, thread_id)
    if thread is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comment not found")
    thesis = _open_thesis(db, user, thread.version)
    db.refresh(thread)  # under the thesis lock, so a resolve made meanwhile is seen
    return thread, thesis


def reply(db: Session, user: User, thread_id: int, body: str) -> None:
    """Any group member or reviewer replies to an open thread, on any version."""
    _limit_comments(user)
    thread, thesis = _thread(db, user, thread_id)
    if thread.resolved:
        raise HTTPException(status.HTTP_409_CONFLICT, "This comment is resolved, so it takes no more replies")
    db.add(FeedbackComment(thread_id=thread.id, author_id=user.id, body=body))
    notification_service.notify(
        db, notification_service.thesis_people(thesis, user), f"New reply on {SECTION_LABELS[thread.section]} (v{thread.version.version_no})",
        f"{user.full_name}: {body}", "/review",
    )
    db.commit()


def resolve(db: Session, user: User, thread_id: int) -> None:
    thread, _ = _thread(db, user, thread_id)
    if thread.resolved:
        raise HTTPException(status.HTTP_409_CONFLICT, "This comment is already resolved")
    thread.resolved = True
    db.commit()
