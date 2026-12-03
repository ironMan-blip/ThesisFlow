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
from app.models.user import MAX_WRONG_CODES, RESEND_AFTER, REVIEW_HOURS, VERIFY_MINUTES, Role, User
from app.schemas.user import MAX_PASSWORD, UserCreate
from app.security import create_access_token, hash_password, verify_password
from app.services import notification_service

_DUMMY_HASH = hash_password("timing-equaliser")
# Same text for every clash, so sign-up can't reveal which IDs or emails have accounts. Someone who really applied
# logs in with their password: login (which needs that password) then says whether the request is waiting or expired.
REGISTER_TAKEN = (
    "This ID number, email or initials can't be registered. If you already applied, log in with your password to see "
    "your request's status. If you didn't, contact the coordinator"
)
CODE_SUBJECT = "Your ThesisFlow verification code"
# Login sends this as detail.reason (with detail.message): the page then asks for the emailed code.
VERIFY_EMAIL = "verify_email"


def new_code() -> str:
    return f"{secrets.randbelow(10**6):06d}"


def _code_hash(user: User, code: str) -> str:
    # Keyed, so the stored hash of a 6-digit code can't be reversed by trying all million codes without the secret.
    return hmac.new(settings.jwt_secret.encode(), f"{user.id_number}:{code}".encode(), hashlib.sha256).hexdigest()


def _send_code(db: Session, user: User, now: datetime) -> None:
    """A new code for an unverified sign-up, by email; it replaces the last one. Commits, which sends it at once."""
    code = new_code()
    user.verification_code_hash, user.verification_sent_at = _code_hash(user, code), now
    notification_service.email_without_account(
        db, user.email, user.full_name, f"{CODE_SUBJECT}: {code}",
        f"Your ThesisFlow verification code is {code}. Enter it on the sign-up page to send your request to the "
        f"coordinator. It works until {notification_service.dhaka(user.request_expires_at)}.\n\n"
        "If you didn't sign up for ThesisFlow, ignore this email: without the code nobody can use your address.",
    )
    db.commit()


def get_by_email(db: Session, email: str) -> User | None:
    # Emails are stored lowercase, so every lookup goes through here.
    return db.scalar(select(User).where(User.email == email.lower()))


def get_by_id_number(db: Session, id_number: str) -> User | None:
    return db.scalar(select(User).where(User.id_number == id_number))


def get_by_initials(db: Session, initials: str) -> User | None:
    return db.scalar(select(User).where(User.initials == initials))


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
        raise HTTPException(status.HTTP_409_CONFLICT, "Email, ID number or initials already registered, try again")
    db.refresh(user)
    return user


def register(db: Session, data: UserCreate) -> User:
    # Every sign-up first verifies its email with a code, then waits for the coordinator to approve before the user
    # can log in.
    now = datetime.now(timezone.utc)
    # Locked, so a coordinator approving one of these at the same moment is either seen here as approved, or
    # finds it gone; never an approved account deleted, or a 500 from approving a deleted row.
    clash = (User.id_number == data.id_number) | (User.email == data.email.lower())
    if data.initials:
        clash |= User.initials == data.initials
    rows = db.scalars(select(User).where(clash).with_for_update().execution_options(populate_existing=True)).all()
    existing = [u for u in rows if u.id_number == data.id_number or u.email == data.email.lower()]
    if any(u.approved or now < u.request_expires_at for u in existing):
        # One message for every clash, so sign-up can't be used to find out which IDs or emails have accounts.
        raise HTTPException(status.HTTP_409_CONFLICT, REGISTER_TAKEN)
    # The request lapsed (never verified, or nobody reviewed it in time): the new submission replaces it. A lapsed
    # request also stops reserving its initials; a live holder is refused by create_user.
    stale = existing + [
        u for u in rows if u not in existing and u.initials == data.initials and not u.approved
        and now >= u.request_expires_at
    ]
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
    for i, (key, limit) in enumerate(keys):
        if retry := rate_limit.hit(key, limit):
            for done, _ in keys[:i]:
                rate_limit.unhit(done)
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
    """Why an unapproved sign-up can't go on, if it can't. register() replaces a lapsed request."""
    if now < user.request_expires_at:
        if user.email_verified_at is None and user.verification_attempts >= MAX_WRONG_CODES:
            return HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Too many wrong codes. Register again after {notification_service.dhaka(user.request_expires_at)}",
            )
        return None
    if user.email_verified_at is None:
        return HTTPException(
            status.HTTP_403_FORBIDDEN, f"You didn't verify your email within {VERIFY_MINUTES} minutes. Register again"
        )
    return HTTPException(status.HTTP_403_FORBIDDEN, "Your registration request expired without a decision. Register again")


def login(db: Session, id_number: str, password: str, ip: str, device: str | None = None) -> str:
    user = _authenticate(db, id_number, password, ip, device)
    if not user.approved:
        if lapsed := _lapsed(user, datetime.now(timezone.utc)):
            raise lapsed
        if user.email_verified_at is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, {
                "reason": VERIFY_EMAIL,
                "message": f"Verify your email first: enter the code we sent to {user.email}.",
            })
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Your registration request is waiting for coordinator approval (within {REVIEW_HOURS} hours of "
            "verifying your email)",
        )
    rate_limit.remember_ip(id_number[:32], ip)
    return create_access_token(user.id, user.password_hash, user.session_epoch)


def _unverified(db: Session, id_number: str, password: str, ip: str) -> tuple[User, datetime]:
    """The caller's own sign-up, row-locked, if it is still waiting for its email to be verified."""
    user = _authenticate(db, id_number, password, ip)
    # Locked: parallel guesses must each count, and a code sent meanwhile must be seen.
    user = db.scalar(select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True))
    now = datetime.now(timezone.utc)
    if user is None:  # the request lapsed and was removed just now
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"You didn't verify your email within {VERIFY_MINUTES} minutes. Register again")
    if user.email_verified_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Your email is already verified")
    if lapsed := _lapsed(user, now):
        raise lapsed
    return user, now


def verify_email(db: Session, id_number: str, password: str, code: str, ip: str) -> User:
    """The sign-up's code from its email: verified, the request goes to the coordinator."""
    user, now = _unverified(db, id_number, password, ip)
    if not hmac.compare_digest(user.verification_code_hash or "", _code_hash(user, code)):
        user.verification_attempts += 1
        db.commit()
        if lapsed := _lapsed(user, now):
            raise lapsed
        left = MAX_WRONG_CODES - user.verification_attempts
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Wrong code. Use the latest code we emailed you ({left} tries left)"
        )
    user.email_verified_at, user.verification_code_hash = now, None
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
    _send_code(db, user, now)


def logout_everywhere(db: Session, user: User) -> None:
    # Bumped in SQL, so two logouts at once both count; every token issued before this stops working.
    db.execute(update(User).where(User.id == user.id).values(session_epoch=User.session_epoch + 1))
    db.commit()
