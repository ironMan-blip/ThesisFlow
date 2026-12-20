import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, InvalidRequestError
from sqlalchemy.orm import Session

from app import rate_limit, uploads
from app.config import settings
from app.models.milestone import Phase
from app.models.proposal import Proposal, ProposalVersion
from app.models.thesis import TITLE_CHANGE_WINDOW, Thesis, ThesisStatus, TitleChange
from app.models.user import Role, User
from app.schemas.proposal import MAX_ABSTRACT_CHARS, MAX_TITLE_CHARS, ProposalOut, TitleChangeOut
from app.services import notification_service, progress_service, semester_service, thesis_service
from app.text import plain

# Each new version is a stored PDF and versions are never deleted (SRS F11), so without a cap one student could fill the disk.
MAX_VERSIONS_PER_PHASE = 20


def _upload_block(
    db: Session, user: User, s: progress_service.Standing | None = None
) -> tuple[str | None, progress_service.Standing]:
    """Why this student can't upload right now (None means they can), and their standing (pass it if known)."""
    s = s or progress_service.standing(db, user)
    thesis = user.thesis
    if s.frozen:
        if user.restart_pending or user.restart_approved:
            return f"{s.frozen_reason}, so your account is frozen until you start fresh at P1", s
        return f"{s.frozen_reason}, so your account is frozen. Ask to restart at P1 on the Thesis page", s
    if thesis is None:
        return "Form a thesis group first: choose a supervisor on the Thesis page", s
    if user.phase is None:  # the group's phase; none once the thesis is completed
        return "Your thesis is complete", s
    extended = s.group_milestone is not None and s.group_milestone.extended_due_at is not None
    # An approved extension (F15) is this group's own deadline: it may upload until it ends, phase closed or not.
    if not extended and not semester_service.is_phase_open(db, user.phase):
        return f"{user.phase.value} is currently closed by the coordinator", s
    if thesis.status == ThesisStatus.pending:
        return "Your supervisor has not accepted your thesis group yet", s
    if thesis.status != ThesisStatus.active or (user.phase == Phase.P1 and not thesis.p1_registered):
        window = progress_service.registration_window(db)
        if window and datetime.now(timezone.utc) <= window[1]:  # open now, or opens later this semester
            return "Register your group for P1 on the Thesis page first", s
        return "Your group isn't registered for P1, and P1 registration is closed, so wait for next semester", s
    if s.template is None:
        return f"The {user.phase.value} timeline is not set yet", s
    now = datetime.now(timezone.utc)
    if now > s.closes_at:
        return f"The {user.phase.value} deadline and grace period have passed", s
    if s.submitted_at is not None and s.submitted_at <= s.due_at < now:
        # Grace is for groups that are late; a new upload now would turn an on-time submission late.
        return f"You submitted {user.phase.value} on time, so it is final now that the due date has passed", s
    return None, s


def get_mine(db: Session, user: User) -> ProposalOut:
    block, s = _upload_block(db, user)
    thesis = user.thesis
    latest = thesis.title_changes[0] if thesis and thesis.title_changes else None
    title_block = _title_change_block(db, thesis) if thesis else None
    return ProposalOut(
        versions=thesis.versions if thesis else [],
        thesis_code=thesis and thesis.code,
        phase=user.phase,
        upload_block=block,
        freeze_at=s.closes_at if block is None and s.submitted_at is None and datetime.now(timezone.utc) > s.due_at else None,
        title=thesis and thesis.title,
        abstract=thesis and thesis.abstract,
        title_change=latest and TitleChangeOut.model_validate(latest),
        can_request_title_change=thesis is not None and title_block is None,
        title_change_block=title_block,
    )


def _clean(title: str, abstract: str) -> tuple[str, str]:
    # Browsers send form uploads with CRLF but JSON (title change) with LF; one form, so the exact-match check holds.
    title, abstract = (plain(s.replace("\r\n", "\n").replace("\r", "\n")).strip() for s in (title, abstract))
    if not title or len(title) > MAX_TITLE_CHARS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Title must be 1 to {MAX_TITLE_CHARS} characters")
    if not abstract or len(abstract) > MAX_ABSTRACT_CHARS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Abstract must be 1 to {MAX_ABSTRACT_CHARS} characters")
    return title, abstract


def _require_visible(title: str, abstract: str) -> None:
    # Only where a title is set (first upload, title change). Later uploads must match the saved title exactly,
    # so one saved before this rule still uploads, and the group can change it to a clean one.
    for name, text, extra in (("Title", title, ""), ("Abstract", abstract, "\n\t")):
        if not _visible(text, extra):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"{name} must contain letters or digits and no hidden or control characters",
            )


def _visible(text: str, extra: str) -> bool:
    # strip() keeps zero-width and control characters, so "​" alone would pass as a title. Same rule as
    # sign-up names: ZWNJ/ZWJ are allowed (Bengali text needs them); extra is what else may appear (abstract line breaks).
    return any(c.isalnum() for c in text) and all(c.isprintable() or c in "‌‍" + extra for c in text)


def _check_title(thesis: Thesis | None, title: str, abstract: str) -> None:
    # The first upload sets them (thesis.title is None until then); after that only an approved change moves them.
    if thesis is None or thesis.title is None:
        return
    wrong = [name for name, given, kept in (("title", title, thesis.title), ("abstract", abstract, thesis.abstract)) if given != kept]
    if wrong:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Wrong {' and '.join(wrong)}: uploads must use your thesis's {' and '.join(wrong)} exactly. "
            "To change them, request it from your supervisor on this page (allowed once)",
        )


def _title_change_block(db: Session, thesis: Thesis) -> str | None:
    """Why this thesis can't request a title and abstract change now (None means it can)."""
    if thesis.title is None:
        return "Upload your first version first: it sets your title and abstract"
    if thesis.status != ThesisStatus.active:
        return "Only an active thesis can change its title and abstract"
    if progress_service.thesis_standing(db, thesis).frozen:
        return "Your group is frozen, so it can't change its title and abstract"
    if thesis.supervisor_id is None:
        return "Your thesis has no supervisor to approve a change"
    statuses = {c.status for c in thesis.title_changes}
    if "approved" in statuses:
        return "You've already used your one title and abstract change"
    if "pending" in statuses:
        return "Your change request is still waiting for your supervisor"
    return None


def _lock_thesis(db: Session, user: User) -> Thesis | None:
    # Row lock so two uploads on one thesis never race on version numbers. populate_existing: the thesis may already
    # be loaded from before the lock, and a title set or changed meanwhile must be seen.
    return db.scalar(select(Thesis).where(Thesis.id == user.thesis_id).with_for_update().execution_options(populate_existing=True))


def _refresh_user(db: Session, user: User) -> None:
    # Re-read under the thesis lock: the semester may have moved on, or the account been deleted, since the request began.
    try:
        db.refresh(user)
    except InvalidRequestError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This account no longer exists") from None


def _save_pdf(file: UploadFile) -> tuple[str, int]:
    """Stream the upload to disk. Rejects non-PDF and oversized files. Returns the stored name and size."""
    max_bytes = settings.max_upload_mb * 1024 * 1024
    head = file.file.read(5)
    if head != b"%PDF-":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "File must be a PDF")
    stored = f"{uuid.uuid4().hex}.pdf"
    path = uploads.folder("proposals") / stored
    size = len(head)
    try:
        with path.open("wb") as out:
            out.write(head)
            while chunk := file.file.read(uploads.CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(
                        status.HTTP_413_CONTENT_TOO_LARGE, f"File is larger than {settings.max_upload_mb} MB"
                    )
                out.write(chunk)
        uploads.scan(path)  # before parsing, so pypdf never reads a known-bad file
        uploads.check_pdf(path)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return stored, path.stat().st_size  # the checked rewrite's size, not the upload's


def _check_version_cap(db: Session, user: User) -> None:
    if db.scalar(select(func.count()).where(progress_service.phase_uploads(user))) >= MAX_VERSIONS_PER_PHASE:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"You've uploaded {MAX_VERSIONS_PER_PHASE} versions this phase, the most allowed",
        )


def upload_version(db: Session, user: User, title: str, abstract: str, file: UploadFile) -> ProposalOut:
    # Uploads always go to the student's current phase, under their thesis ID.
    if retry := rate_limit.hit(("upload", str(user.id)), rate_limit.UPLOADS_PER_USER):
        raise rate_limit.too_many(retry)
    if block := _upload_block(db, user)[0]:
        raise HTTPException(status.HTTP_409_CONFLICT, block)
    title, abstract = _clean(title, abstract)
    _check_title(user.thesis, title, abstract)  # before storing the file, so a wrong title fails fast
    if user.thesis is None or user.thesis.title is None:
        _require_visible(title, abstract)  # this upload sets them; if another sets them first, _check_title below holds
    _check_version_cap(db, user)  # also before storing: a student at the cap can't make the server save and scan files

    stored, size = _save_pdf(file)
    keep_new_file = True
    try:
        thesis = _lock_thesis(db, user)
        # Checked again under the lock: grace may have ended, or the semester moved on, while the file was saved.
        _refresh_user(db, user)
        if block := _upload_block(db, user)[0]:
            raise HTTPException(status.HTTP_409_CONFLICT, block)
        if thesis is None or thesis.id != user.thesis_id:
            # The lock used the thesis id read before the refresh: the student left that group meanwhile.
            raise HTTPException(status.HTTP_409_CONFLICT, "Your thesis group changed during the upload, try again")
        _check_title(thesis, title, abstract)  # again under the lock: a change may have been approved meanwhile
        if thesis.title is None:
            thesis.title, thesis.abstract = title, abstract
        proposal = thesis.proposal
        if proposal is None:
            proposal = Proposal(thesis_id=thesis.id)
            db.add(proposal)
            db.flush()
        gm = progress_service.group_milestone(db, user, create=True)
        version_no = 1 + (db.scalar(
            select(func.max(ProposalVersion.version_no)).where(ProposalVersion.proposal_id == proposal.id)
        ) or 0)
        # Some browsers send the full Windows path ("C:\Users\me\p.pdf"): keep only its last part, like expense receipts.
        name = Path((file.filename or "").replace("\\", "/")).name[:255]
        # Every upload is a new version (SRS F11), even an identical file. Counted again under the thesis lock,
        # so parallel uploads can't both slip under the cap.
        _check_version_cap(db, user)
        db.add(ProposalVersion(
            proposal_id=proposal.id,
            version_no=version_no,
            phase=user.phase,
            title=title,
            abstract=abstract,
            # Fall back to a plain name for "..", a non-.pdf name, or hidden characters: a right-to-left override
            # makes "x‮fdp.exe" show as "xexe.pdf" but download as an .exe.
            # A leading dot (".pdf") would save as a hidden file.
            original_filename=(
                name if _visible(name, "") and name.lower().endswith(".pdf") and not name.startswith(".") else "proposal.pdf"
            ),
            stored_filename=stored,
            size_bytes=size,
            uploaded_by_id=user.id,
        ))
        progress_service.sync_deliverable(db, gm, user)
        notification_service.notify(
            db, notification_service.thesis_people(thesis, user), f"New proposal version v{version_no}",
            f"{user.full_name} uploaded version {version_no} for {user.phase.value}: {title}", "/review",
        )
        db.commit()
    except BaseException as exc:
        db.rollback()
        keep_new_file = False
        if isinstance(exc, IntegrityError):
            raise HTTPException(status.HTTP_409_CONFLICT, "Another upload happened at the same time, try again") from None
        raise
    finally:
        if not keep_new_file:
            (uploads.folder("proposals") / stored).unlink(missing_ok=True)
    db.refresh(thesis)
    return get_mine(db, user)


def request_title_change(db: Session, user: User, title: str, abstract: str) -> ProposalOut:
    """Student: ask the supervisor to change the thesis title and abstract. Only one change is ever approved, and the
    supervisor has TITLE_CHANGE_WINDOW to accept it."""
    title, abstract = _clean(title, abstract)
    _require_visible(title, abstract)
    thesis = _lock_thesis(db, user)
    if thesis is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Form a thesis group first")
    if block := _title_change_block(db, thesis):
        raise HTTPException(status.HTTP_409_CONFLICT, block)
    if (title, abstract) == (thesis.title, thesis.abstract):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That is already your title and abstract")
    db.add(TitleChange(thesis_id=thesis.id, title=title, abstract=abstract))
    notification_service.notify(
        db, [thesis.supervisor], "Title change requested",
        f"{user.full_name} asked to change the title to: {title}. Decide within {TITLE_CHANGE_WINDOW.days} days.", "/theses",
    )
    db.commit()
    db.refresh(thesis)
    return get_mine(db, user)


def decide_title_change(db: Session, supervisor: User, change_id: int, approve: bool) -> None:
    """The thesis's supervisor (not the co-supervisor): accept or reject a waiting change request."""
    change = db.get(TitleChange, change_id)
    thesis = change and db.scalar(select(Thesis).where(Thesis.id == change.thesis_id).with_for_update())
    if thesis is None or thesis.supervisor_id != supervisor.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No title change request with that id")
    db.refresh(change)
    if change.status == "expired":
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"This request expired: it had to be accepted within {TITLE_CHANGE_WINDOW.days} days. The group can ask again"
        )
    if change.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "This request is already decided")
    if approve and thesis.status != ThesisStatus.active:
        # Same rule as asking: a dropped or completed thesis keeps its title. Rejecting still clears the request.
        raise HTTPException(status.HTTP_409_CONFLICT, "Only an active thesis can change its title and abstract")
    if approve and progress_service.thesis_standing(db, thesis).frozen:
        raise HTTPException(status.HTTP_409_CONFLICT, "This group is frozen, so it can't change its title and abstract")
    change.decided_at, change.approved = datetime.now(timezone.utc), approve
    if approve:
        thesis.title, thesis.abstract = change.title, change.abstract
    notification_service.notify(
        db, thesis.members, f"Title change {'approved' if approve else 'rejected'}",
        f"{supervisor.full_name} {'approved' if approve else 'rejected'} the new title: {change.title}", "/proposal",
    )
    db.commit()


def get_version_file(db: Session, user: User, version_id: int) -> tuple[Path, str]:
    version = db.get(ProposalVersion, version_id)
    thesis = version and version.proposal.thesis
    # can_view lets a requester who left still read the thesis; while teammates carry it on, its new versions aren't theirs.
    left_live_group = (
        thesis is not None and user.role == Role.student and user.thesis_id != thesis.id and bool(thesis.members)
    )
    if thesis is None or not thesis_service.can_view(user, thesis) or left_live_group:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Version not found")
    path = uploads.folder("proposals") / version.stored_filename
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File is missing on the server")
    return path, version.original_filename


def count_title_changes(db: Session, supervisor: User) -> int:
    """Waiting list in the bell: change requests waiting for their decision. Polled with the bell, so counted in SQL."""
    return db.scalar(
        select(func.count(TitleChange.id)).join(Thesis).where(
            Thesis.supervisor_id == supervisor.id,
            TitleChange.decided_at.is_(None),
            TitleChange.created_at > datetime.now(timezone.utc) - TITLE_CHANGE_WINDOW,
        )
    )
