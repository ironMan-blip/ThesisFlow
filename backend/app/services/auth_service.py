import hashlib
import hmac
import secrets
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import rate_limit
from app.config import settings
from app.models.user import (
    CODE_DIGITS, MAX_WRONG_CODES, RESEND_AFTER, RESET_LOCKOUT, RESET_MINUTES, RESET_WINDOW, SIGNUP_HOLD, SIGNUP_HOLD_MINUTES,
    VERIFY_MINUTES, Role, User,
)
from app.schemas.user import MAX_PASSWORD, UserCreate
from app.security import create_access_token, hash_password, verify_password
from app.services import notification_service

_DUMMY_HASH = hash_password("timing-equaliser")
# Same text for every clash, so sign-up can't reveal which IDs or emails have accounts. Someone who really applied
# logs in with their password: login (which needs that password) then says whether the code is still awaited or expired.
REGISTER_TAKEN = (
    "This ID number, email or initials can't be registered. If you already applied, log in with your password to see "
    f"your request's status. A sign-up still waiting for its code holds them for up to {SIGNUP_HOLD_MINUTES} minutes, "
    "so try again after that. If it still fails, contact the coordinator"
)
CODE_SUBJECT = "Your ThesisFlow verification code"
# Login sends this as detail.reason (with detail.message): the page then asks for the emailed code.
VERIFY_EMAIL = "verify_email"


def new_code() -> str:
    return f"{secrets.randbelow(10**CODE_DIGITS):0{CODE_DIGITS}d}"


def _code_hash(user: User, code: str) -> str:
    # Keyed, so the stored hash of a short numeric code can't be reversed by trying all million codes without the secret.
    return hmac.new(settings.jwt_secret.encode(), f"{user.id_number}:{code}".encode(), hashlib.sha256).hexdigest()


def _send_code(db: Session, user: User, now: datetime) -> None:
    """A new code for an unverified sign-up, by email; it replaces the last one. Commits, which sends it at once."""
    code = new_code()
    user.verification_code_hash, user.verification_sent_at = _code_hash(user, code), now
    notification_service.email_without_account(
        db, user.email, f"{CODE_SUBJECT}: {code}",
        f"Your ThesisFlow verification code is {code}. Enter it on the sign-up page to activate your account. "
        f"It works until {notification_service.dhaka(user.request_expires_at)}.\n\n"
        "If you didn't sign up for ThesisFlow, ignore this email: without the code nobody can use your address.",
        expires_at=user.request_expires_at, replaces=CODE_SUBJECT,
    )
    db.commit()


def _limit_code_emails(email: str, ip: str) -> int | None:
    """Count a code email from this IP (rate_limit.CODE_EMAILS_PER_IP_DAY); seconds to wait if over. Fake mail is free."""
    if notification_service.is_fake(email):
        return None
    return rate_limit.hit(("code-emails", ip), rate_limit.CODE_EMAILS_PER_IP_DAY, rate_limit.DAY_SECONDS)


def _too_many_codes(retry: int, what: str) -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS, f"Too many {what} from this network today. Try again later",
        headers={"Retry-After": str(retry)},
    )


def get_by_email(db: Session, email: str) -> User | None:
    # Emails are stored lowercase, so every lookup goes through here.
    return db.scalar(select(User).where(User.email == email.lower()))


def get_by_id_number(db: Session, id_number: str) -> User | None:
    return db.scalar(select(User).where(User.id_number == id_number))


def get_by_initials(db: Session, initials: str) -> User | None:
    return db.scalar(select(User).where(User.initials == initials))


def lock_user(db: Session, *where) -> User | None:
    """The matching account, row-locked and re-read, so a change made by a parallel request is seen, not overwritten."""
    return db.scalar(select(User).where(*where).with_for_update().execution_options(populate_existing=True))


def create_user(
    db: Session, email: str, id_number: str, full_name: str, password: str, role: Role, approved: bool = True,
    initials: str | None = None,
) -> User:
    if get_by_email(db, email):
        raise HTTPException(status.HTTP_409_CONFLICT, "User already exists")
    if get_by_id_number(db, id_number):
        raise HTTPException(status.HTTP_409_CONFLICT, "ID number already registered")
    if initials and get_by_initials(db, initials):
        raise HTTPException(status.HTTP_409_CONFLICT, "Initials already registered")
    user = User(
        email=email.lower(),
        id_number=id_number,
        full_name=full_name,
        initials=initials,
        password_hash=hash_password(password),
        role=role,
        approved=approved,
    )
    if approved:
        user.email_verified_at = datetime.now(timezone.utc)  # only sign-ups prove their email with a code
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # A parallel sign-up took the same email, ID number or initials after the checks above.
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email, ID number or initials already registered, try again") from None
    db.refresh(user)
    return user


def register(db: Session, data: UserCreate, ip: str) -> User:
    # Every sign-up verifies its email with a code; entering it approves the account, and then the user can log in.
    now = datetime.now(timezone.utc)
    # Locked, so a sign-up verifying at the same moment is either seen here as approved, or finds itself gone;
    # never an approved account deleted.
    email = data.email.lower()
    clash = (User.id_number == data.id_number) | (User.email == email)
    if data.initials:
        clash |= User.initials == data.initials
    rows = db.scalars(select(User).where(clash).with_for_update().execution_options(populate_existing=True)).all()
    # Taken: an account (an approved initials holder is refused by create_user), or a waiting sign-up still held.
    if any(u.approved for u in rows if u.id_number == data.id_number or u.email == email) or not all(
        u.approved or _replaceable(u, email, data.password, now) for u in rows
    ):
        # One message for every clash, so sign-up can't be used to find out which IDs or emails have accounts.
        raise HTTPException(status.HTTP_409_CONFLICT, REGISTER_TAKEN)
    if retry := _limit_code_emails(email, ip):  # nothing changed yet: the stale rows below go only with a sent code
        raise _too_many_codes(retry, "sign-ups")
    # Every other unverified sign-up in the way is replaced: it proves nothing yet, so once its hold is over it must
    # not keep the real owner of an ID, email or initials out by re-registering.
    stale = [u for u in rows if not u.approved]
    for u in stale:
        db.delete(u)
    db.flush()
    try:
        user = create_user(
            db, data.email, data.id_number, data.full_name, data.password, data.role, approved=False, initials=data.initials
        )
    except HTTPException as exc:
        if exc.status_code != status.HTTP_409_CONFLICT:
            raise
        # create_user names the clash (initials, or a parallel sign-up); sign-up must not say which.
        raise HTTPException(status.HTTP_409_CONFLICT, REGISTER_TAKEN) from None
    _send_code(db, user, now)
    db.refresh(user)
    return user


def _replaceable(user: User, email: str, password: str, now: datetime) -> bool:
    """Whether a new sign-up may replace this waiting (unapproved) one: once SIGNUP_HOLD is over, or at once by its own
    password under another email (fixing a typo). Never at once for the same email: re-registering would give someone
    guessing that inbox's code a fresh set of tries."""
    if now >= user.created_at + SIGNUP_HOLD:
        return True
    return user.email != email and verify_password(password[:MAX_PASSWORD], user.password_hash)


def ensure_admin(db: Session) -> User:
    """Make the single coordinator account match ADMIN_NAME / ADMIN_EMAIL / ADMIN_ID_NUMBER / ADMIN_PASSWORD. Runs at startup."""
    # Found by role, not ID or email, so changing either renames the one account instead of adding a second.
    user = db.scalars(select(User).where(User.role == Role.coordinator).order_by(User.id)).first()
    if user is None:
        return create_user(
            db, settings.admin_email, settings.admin_id_number, settings.admin_name, settings.admin_password, Role.coordinator
        )
    email = settings.admin_email.lower()
    for other in (get_by_id_number(db, settings.admin_id_number), get_by_email(db, email)):
        if other is not None and other.id != user.id:
            raise RuntimeError(f"ADMIN_ID_NUMBER / ADMIN_EMAIL already belong to another account (id {other.id})")
    user.approved, user.email, user.id_number, user.full_name = True, email, settings.admin_id_number, settings.admin_name
    if not verify_password(settings.admin_password, user.password_hash):
        user.password_hash = hash_password(settings.admin_password)
    db.commit()
    return user


def _authenticate(db: Session, id_number: str, password: str, ip: str, device: str | None = None) -> User:
    """The account for this ID and password, under the login rate limits; 401 if either is wrong. Login and sign-up
    verification share it, so neither can be used to guess passwords past the other's limits."""
    # Per account, not just per IP: stops guessing one password from many IPs or behind one shared IP.
    # Only failed logins count (a right one is taken back), and recorded before hashing so parallel guesses can't slip past.
    # device: the account this browser's device cookie names (security.device_account), if any.
    account = id_number[:32]
    if device == account:
        # A browser that logged in to this account before: its own bucket, which a guesser without the cookie can't fill.
        keys = [(("login", account, "device"), rate_limit.LOGIN_PER_ACCOUNT)]
    else:
        keys = [(("login", account, ip), rate_limit.LOGIN_PER_ACCOUNT)]
        if not rate_limit.is_known_ip(account, ip):
            keys.append((("login", account), rate_limit.LOGIN_PER_ACCOUNT_ALL_IPS))
    if retry := rate_limit.hit_all(keys):
        raise rate_limit.too_many(retry)
    # Sign-up caps passwords at MAX_PASSWORD, so a longer one can't be right; skip hashing a huge input.
    user = get_by_id_number(db, id_number) if len(password) <= MAX_PASSWORD else None
    # Hash even for unknown IDs so response time doesn't reveal which IDs exist.
    if not verify_password(password[:MAX_PASSWORD], user.password_hash if user else _DUMMY_HASH) or user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong ID number or password")
    for key, _ in keys:
        rate_limit.unhit(key)
    return user


def _lapsed(user: User, now: datetime) -> HTTPException | None:
    """Why an unapproved (so unverified) sign-up can't go on, if it can't. register() replaces a lapsed request."""
    if now >= user.request_expires_at:
        return HTTPException(
            status.HTTP_403_FORBIDDEN, f"You didn't verify your email within {VERIFY_MINUTES} minutes. Register again"
        )
    if user.verification_attempts >= MAX_WRONG_CODES:
        return HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Too many wrong codes. Register again after {notification_service.dhaka(user.request_expires_at)}",
        )
    return None


def login(db: Session, id_number: str, password: str, ip: str, device: str | None = None) -> str:
    user = _authenticate(db, id_number, password, ip, device)
    if not user.approved:
        if lapsed := _lapsed(user, datetime.now(timezone.utc)):
            raise lapsed
        raise HTTPException(status.HTTP_403_FORBIDDEN, {
            "reason": VERIFY_EMAIL,
            "message": f"Verify your email first: enter the code we sent to {user.email}.",
        })
    rate_limit.remember_ip(id_number[:32], ip)
    return create_access_token(user.id, user.password_hash, user.session_epoch)


def _unverified(db: Session, id_number: str, password: str, ip: str) -> tuple[User, datetime]:
    """The caller's own sign-up, row-locked, if it is still waiting for its email to be verified (so not approved)."""
    user = _authenticate(db, id_number, password, ip)
    # Locked: parallel guesses must each count, and a code sent meanwhile must be seen.
    user = lock_user(db, User.id == user.id)
    now = datetime.now(timezone.utc)
    if user is None:  # removed just now: it lapsed, or a new sign-up with this ID or initials replaced it
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This sign-up is no longer waiting for a code. Register again")
    if user.approved:
        raise HTTPException(status.HTTP_409_CONFLICT, "Your email is already verified")
    if lapsed := _lapsed(user, now):
        raise lapsed
    return user, now


def verify_email(db: Session, id_number: str, password: str, code: str, ip: str) -> User:
    """The sign-up's code from its email: verified, the account is approved and the user can log in."""
    user, now = _unverified(db, id_number, password, ip)
    # Across sign-ups: a lapsed one can register again with fresh tries, and many emails can be guessed at at once.
    # Counted before checking, like login; a right code is taken back.
    guesses = [] if notification_service.is_fake(user.email) else [
        (("code-ip", ip), rate_limit.WRONG_CODES_PER_IP_DAY),
        # Per IP too: someone guessing at this email from elsewhere must not use up the owner's own tries for a day.
        (("code-email", user.email, ip), rate_limit.WRONG_CODES_PER_EMAIL_DAY),
    ]
    if retry := rate_limit.hit_all(guesses, rate_limit.DAY_SECONDS):
        raise _too_many_codes(retry, "wrong codes")
    if not hmac.compare_digest(user.verification_code_hash or "", _code_hash(user, code)):
        user.verification_attempts += 1
        db.commit()
        if lapsed := _lapsed(user, now):
            raise lapsed
        left = MAX_WRONG_CODES - user.verification_attempts
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Wrong code. Use the latest code we emailed you ({left} tries left)"
        )
    for key, _ in guesses:
        rate_limit.unhit(key)
    user.email_verified_at, user.verification_code_hash, user.approved = now, None, True
    db.commit()
    db.refresh(user)
    return user


def resend_code(db: Session, id_number: str, password: str, ip: str) -> None:
    user, now = _unverified(db, id_number, password, ip)
    if user.verification_sent_at and (wait := user.verification_sent_at + RESEND_AFTER - now).total_seconds() > 0:
        seconds = int(wait.total_seconds()) + 1
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, f"Wait {seconds} seconds before asking for a new code",
            headers={"Retry-After": str(seconds)},
        )
    if retry := _limit_code_emails(user.email, ip):
        raise _too_many_codes(retry, "code emails")
    _send_code(db, user, now)


def check_current_password(db: Session, user: User, current: str, ip: str) -> None:
    """400 unless current is the signed-in user's password: for steps a stolen session must not take alone."""
    try:
        _authenticate(db, user.id_number, current, ip)  # under the login limits, so a stolen session can't guess it
    except HTTPException as exc:
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Wrong current password") from None
        raise


def change_password(db: Session, user: User, current: str, new: str, ip: str) -> str:
    """Set a new password; every older session ends (the token stamp holds the hash). Returns this browser's new token."""
    if user.role == Role.coordinator:
        # ensure_admin resets it to ADMIN_PASSWORD on every start, so a change here would silently undo itself.
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The coordinator's password is ADMIN_PASSWORD in .env")
    check_current_password(db, user, current, ip)
    if new == current:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose a new password, not your current one")
    user.password_hash = hash_password(new)
    user.reset_code_hash, user.reset_attempts = None, 0
    db.commit()
    return create_access_token(user.id, user.password_hash, user.session_epoch)


RESET_SUBJECT = "Your ThesisFlow password reset code"
RESET_REFUSED = "Wrong or expired code. Ask for a new one"


def request_password_reset(db: Session, id_number: str, ip: str) -> None:
    """Email a reset code to the account's address. Says nothing either way, so it can't reveal which IDs exist:
    the route runs it after its reply is sent, so the reply's timing can't either."""
    user = lock_user(db, User.id_number == id_number)
    if user is None or not user.approved or user.role == Role.coordinator:
        return
    now = datetime.now(timezone.utc)
    if user.reset_sent_at:
        if now < user.reset_sent_at + RESEND_AFTER:
            return
        if now >= user.reset_sent_at + RESET_LOCKOUT:
            user.reset_attempts = 0
        elif user.reset_attempts >= MAX_WRONG_CODES:
            return  # out of guesses: no new code (which would restart the lockout) until it ends
    if _limit_code_emails(user.email, ip):
        return
    code = new_code()
    user.reset_code_hash, user.reset_sent_at = _code_hash(user, f"reset:{code}"), now
    notification_service.email_without_account(
        db, user.email, f"{RESET_SUBJECT}: {code}",
        f"Your ThesisFlow password reset code is {code}. It works for {RESET_MINUTES} minutes.\n\n"
        "If you didn't ask to reset your password, ignore this email: your password stays the same.",
        expires_at=now + RESET_WINDOW, replaces=RESET_SUBJECT,
    )
    db.commit()


def reset_password(db: Session, id_number: str, code: str, new: str, ip: str, device: str | None = None) -> None:
    """The emailed code sets a new password and ends every session. One message for every failure.
    device: the account this browser's device cookie names (security.device_account), if any."""
    user = lock_user(db, User.id_number == id_number)
    now = datetime.now(timezone.utc)
    if (
        user is None or user.reset_code_hash is None or user.reset_attempts >= MAX_WRONG_CODES
        or now >= user.reset_sent_at + RESET_WINDOW
    ):
        db.rollback()  # releases the row lock
        raise HTTPException(status.HTTP_400_BAD_REQUEST, RESET_REFUSED)
    # Shares sign-up's per-IP cap, so guessing across many accounts' codes is capped too; a right code is taken back.
    # The account's own MAX_WRONG_CODES always applies. The IP's shared cap is skipped for .test addresses and for a
    # browser that logged in to this account before, so someone else on the same IP can't lock the owner out of it.
    own_device = device is not None and device == id_number[:32]
    guesses = [] if notification_service.is_fake(user.email) or own_device else [
        (("code-ip", ip), rate_limit.WRONG_CODES_PER_IP_DAY)
    ]
    if retry := rate_limit.hit_all(guesses, rate_limit.DAY_SECONDS):
        db.rollback()
        raise _too_many_codes(retry, "wrong codes")
    if not hmac.compare_digest(user.reset_code_hash, _code_hash(user, f"reset:{code}")):
        user.reset_attempts += 1
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, RESET_REFUSED)
    for key, _ in guesses:
        rate_limit.unhit(key)
    if verify_password(new, user.password_hash):
        db.rollback()  # the code stays valid, so they can pick another password with it
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose a new password, not your current one")
    # The owner proved the code, so earlier wrong guesses no longer count against their next reset.
    user.password_hash, user.reset_code_hash, user.reset_attempts = hash_password(new), None, 0
    db.commit()


def logout_everywhere(db: Session, user: User) -> None:
    # Bumped in SQL, so two logouts at once both count; every token issued before this stops working.
    db.execute(update(User).where(User.id == user.id).values(session_epoch=User.session_epoch + 1))
    db.commit()
