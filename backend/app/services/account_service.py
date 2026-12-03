"""Account deletions and the coordinator's account list.

Deleting an account: the user asks with a reason and the coordinator approves or rejects. Approval starts a
DELETION_DELAY wait (the account stays usable, only the coordinator can cancel), then run_due_deletions deletes it.
The coordinator can also delete an account directly: that runs at once and emails the owner the reason.
"""

import logging
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.models.user import DELETION_DELAY, VERIFY_WINDOW, Role, User
from app.services import (
    expense_service, group_service, notification_service, novelty_service, progress_service, proposal_service, thesis_service,
)

DELETED_BY_COORDINATOR = "Your ThesisFlow account was deleted"

log = logging.getLogger(__name__)


def _deletions() -> Select:
    return select(User).where(User.deletion_requested_at.is_not(None))


def purge_lapsed_signups(db: Session, now: datetime | None = None) -> int:
    """Remove sign-ups never verified within VERIFY_WINDOW, so no name, address or password hash is kept of someone
    who has no account. No email: an unverified address may not be theirs. Run by the background job in app.main.
    Returns how many went."""
    now = now or datetime.now(timezone.utc)
    lapsed = select(User).where(User.approved.is_(False), User.created_at <= now - VERIFY_WINDOW)
    # skip_locked: one that register() is replacing or verify_email is approving is left for the next run.
    users = db.scalars(lapsed.with_for_update(skip_locked=True)).all()
    for user in users:
        db.delete(user)
    db.commit()
    return len(users)


def request_deletion(db: Session, user: User, reason: str) -> User:
    # Waits for the coordinator. The user can't take the request back; only the coordinator can reject or cancel it.
    locked = _locked(db, user.id)
    if locked is None:  # deleted after the token was checked
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This account no longer exists")
    _check_deletable(db, locked)
    if locked.deletion_pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "This account's deletion is already requested")
    locked.deletion_requested_at, locked.deletion_reason = datetime.now(timezone.utc), reason
    notification_service.notify(
        db, notification_service.coordinators(db), "Account deletion request",
        f"{locked.full_name} asked to delete their account. Reason: {reason}", "/deletion-requests",
    )
    db.commit()
    db.refresh(locked)
    return locked


def delete_account(db: Session, user_id: int, reason: str) -> None:
    """Coordinator: delete an account now, with no wait, and email the owner the reason."""
    user = _locked(db, user_id)
    if user is None or not user.approved:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No account with that id")
    _check_deletable(db, user)
    # No account left to hold an alert, so the email goes in the outbox on its own.
    notification_service.email_without_account(
        db, user.email, user.full_name, DELETED_BY_COORDINATOR,
        f"The coordinator deleted your ThesisFlow account.\n\nReason: {reason}",
    )
    _delete(db, user)
    db.commit()


def approve_deletion(db: Session, user_id: int) -> User:
    """Coordinator: approve a user's request. The account is deleted DELETION_DELAY from now unless cancelled."""
    user = _locked(db, user_id)
    if user is None or not user.deletion_pending or user.deletion_approved_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No deletion request waiting for approval with that id")
    _check_deletable(db, user)
    user.deletion_approved_at = datetime.now(timezone.utc)
    notification_service.notify(
        db, [user], "Your account deletion was approved",
        f"Your account will be deleted on {notification_service.dhaka(user.deletion_executes_at)}. "
        f"Reason: {user.deletion_reason}. Contact the coordinator before then if this is a mistake.",
        "/account",
    )
    db.commit()
    db.refresh(user)
    return user


def pending_deletions(db: Session) -> list[User]:
    return list(db.scalars(_deletions().order_by(User.deletion_requested_at)))


def _locked(db: Session, user_id: int) -> User | None:
    # Row lock: a cancel and the deletion job must not both act on one account.
    return db.scalar(select(User).where(User.id == user_id).with_for_update().execution_options(populate_existing=True))


def _check_deletable(db: Session, user: User) -> None:
    if user.role == Role.coordinator:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The coordinator account cannot be deleted")
    if user.role == Role.faculty and thesis_service.supervises_live(db, user):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This faculty member supervises or co-supervises a thesis that isn't completed or dropped yet, so the account is kept",
        )


def pending_counts(db: Session, user: User) -> dict[str, int]:
    # Badge counts keyed by tool: the coordinator decides account requests, faculty answer supervision and title requests.
    if user.role == Role.faculty:
        counts = {"theses": thesis_service.count_requests(db, user) + proposal_service.count_title_changes(db, user)}
        if waiting := expense_service.count_pending(db, user):  # expenses waiting for the supervisor's decision
            counts["expenses"] = waiting
        if unread := novelty_service.count_unread(db, user):  # new papers close to a group's topic
            counts["novelty"] = unread
        return counts
    if user.role == Role.student:
        counts = {}
        if n := group_service.count_invitations(db, user):
            counts["thesis"] = n
        if unread := novelty_service.count_unread(db, user):  # new papers close to the group's topic
            counts["novelty"] = unread
        return counts
    # Polled every 10s by the UI, so count in SQL instead of loading the rows.
    count = lambda q: db.scalar(q.with_only_columns(func.count()))
    return {
        "deletion_requests": count(_deletions().where(User.deletion_approved_at.is_(None))),  # awaiting a decision
        "restart_requests": progress_service.count_restarts(db),
    }


def list_accounts(db: Session, role: Role | None = None, id_prefix: str = "") -> list[User]:
    # Unapproved sign-ups (email not verified yet) are not accounts.
    # The coordinator is the admin login, not a member account.
    query = select(User).where(
        User.approved.is_(True), User.role != Role.coordinator, User.id_number.startswith(id_prefix, autoescape=True)
    )
    if role:
        query = query.where(User.role == role)
    return list(db.scalars(query.order_by(User.role, User.full_name)))


def _delete(db: Session, user: User) -> None:
    # The thesis and every proposal version stay as an archive; the foreign keys only clear the user.
    group_service.drop_membership(db, user)  # hands leadership on before the user row goes
    progress_service.release_thesis(db, user)  # the other members keep the thesis; the last one out archives it
    if user.role == Role.faculty:
        thesis_service.drop_requests_to(db, user)  # supervises_live already ruled out any group they accepted
    db.delete(user)


def _clear_deletion(user: User) -> None:
    user.deletion_requested_at = user.deletion_approved_at = user.deletion_reason = None


def cancel_deletion(db: Session, user_id: int) -> User:
    """Coordinator only: rejects a request, or cancels an approved one any time before it runs."""
    user = _locked(db, user_id)
    if user is None or not user.deletion_pending:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No deletion request with that id")
    title = "Your account deletion was cancelled" if user.deletion_approved_at else "Your account deletion request was rejected"
    _clear_deletion(user)
    notification_service.notify(db, [user], title, "Your account stays.", "/account")
    db.commit()
    db.refresh(user)
    return user


def run_due_deletions(db: Session, now: datetime | None = None) -> int:
    """Delete every account whose wait is over. Run by the background job in app.main. Returns how many went."""
    cutoff = (now or datetime.now(timezone.utc)) - DELETION_DELAY
    deleted = 0
    for user_id in list(db.scalars(select(User.id).where(User.deletion_approved_at <= cutoff))):
        # One account per transaction; skip_locked leaves an account a cancel is working on for the next run.
        user = db.scalar(
            select(User).where(User.id == user_id, User.deletion_approved_at <= cutoff).with_for_update(skip_locked=True)
        )
        if user is None:
            continue  # cancelled meanwhile, or locked right now
        try:
            _check_deletable(db, user)
        except HTTPException as exc:
            # Things changed during the wait (e.g. the faculty member took on a thesis): keep the account.
            log.warning("Scheduled deletion of user %s cancelled: %s", user.id, exc.detail)
            _clear_deletion(user)
            notification_service.notify(db, [user], "Your account deletion was cancelled", exc.detail, "/account")
        else:
            _delete(db, user)
            deleted += 1
        db.commit()
    return deleted
