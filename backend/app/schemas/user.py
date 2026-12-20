from datetime import datetime
from typing import Annotated, Literal

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationInfo, computed_field, field_validator

from app.config import settings
from app.models.milestone import Phase
from app.models.user import CODE_DIGITS, DELETION_DAYS, ID_DIGITS, VERIFY_MINUTES, Role
from app.passwords import MAX_PASSWORD, MIN_PASSWORD, PASSWORD_HINT, check_strength
from app.text import plain


# A reason in a sentence or more, never a single word: every delete is explained, by whoever asks for it.
MIN_REASON_CHARS, MAX_REASON_CHARS = 20, 2000

# Sign-up is BRAC University only: students use the student domain, faculty the staff one.
EMAIL_DOMAINS = {Role.student: "g.bracu.ac.bd", Role.faculty: "bracu.ac.bd"}
# Fake addresses for testing, on the reserved .test top-level domain, so no real inbox can ever get their mail.
# Sign-up takes them only while fake mail is on (settings.fake_mail_host); their mail goes to the mail catcher.
TEST_EMAIL_DOMAINS = {Role.student: "g.bracu.test", Role.faculty: "bracu.test"}


def email_domains(role: Role) -> list[str]:
    return [EMAIL_DOMAINS[role]] + ([TEST_EMAIL_DOMAINS[role]] if settings.fake_mail_host else [])
MAX_INITIALS = 10  # faculty only
CODE_PATTERN = rf"^[0-9]{{{CODE_DIGITS}}}$"


def check_id_number(v: str) -> str:
    if not (len(v) == ID_DIGITS and v.isascii() and v.isdigit()):
        raise ValueError(f"ID number must be exactly {ID_DIGITS} digits")
    return v


class SignupRoleOut(BaseModel):
    role: Role
    email_domain: str
    test_email_domain: str | None  # only while fake mail is on
    needs_initials: bool


class SignupOptionsOut(BaseModel):
    """What the sign-up form shows, from the same rules UserCreate enforces."""

    # Built per request: whether fake mail is on can change (tests turn it on and off).
    roles: list[SignupRoleOut] = Field(default_factory=lambda: [
        SignupRoleOut(role=r, email_domain=d, test_email_domain=TEST_EMAIL_DOMAINS[r] if settings.fake_mail_host else None,
                      needs_initials=r == Role.faculty)
        for r, d in EMAIL_DOMAINS.items()
    ])
    verify_minutes: int = VERIFY_MINUTES
    min_password: int = MIN_PASSWORD
    max_password: int = MAX_PASSWORD
    password_hint: str = PASSWORD_HINT
    max_initials: int = MAX_INITIALS
    id_digits: int = ID_DIGITS
    code_digits: int = CODE_DIGITS


class DeletionReasonIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=MIN_REASON_CHARS, max_length=MAX_REASON_CHARS)]

    @field_validator("reason")
    @classmethod
    def visible_reason(cls, v: str) -> str:
        # Same rule as names and comments: 20 zero-width or control characters must not count as a reason.
        v = plain(v).strip()
        if not any(c.isalnum() for c in v) or not all(c.isprintable() or c in "‌‍\n\t" for c in v):
            raise ValueError("Reason must contain letters and no hidden or control characters")
        if len(v) < MIN_REASON_CHARS:  # again: plain() drops soft hyphens, which counted toward the length above
            raise ValueError(f"Reason must be at least {MIN_REASON_CHARS} characters")
        return v


class DeletionRequestIn(DeletionReasonIn):
    """The owner's own deletion request: their password too, so a stolen session can't ask for it alone."""

    current_password: str = Field(max_length=1024)


class UserCreate(BaseModel):
    # Run validators on defaults too, so faculty cannot skip initials by leaving them out.
    model_config = ConfigDict(validate_default=True)

    # Coordinator is the single admin account from settings; nobody can sign up as one.
    # Declared before email so the email check can read it.
    role: Literal[Role.student, Role.faculty] = Role.student
    email: str = Field(max_length=255)
    id_number: str
    # Stripped, so a name of only spaces (empty first name and avatar) is refused.
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    password: str = Field(min_length=MIN_PASSWORD, max_length=MAX_PASSWORD)
    initials: str | None = None  # faculty only

    @field_validator("email")
    @classmethod
    def university_email(cls, v: str, info: ValidationInfo) -> str:
        role = info.data.get("role")
        if role not in EMAIL_DOMAINS:
            return v  # role itself failed validation and is reported on its own
        fake = settings.fake_mail_host is not None
        try:
            # ASCII only: a non-ASCII address can't go in an email header, so it would never get its code or any alert.
            # test_environment: lets the reserved .test domains through, only while fake mail catches them.
            v = validate_email(v, check_deliverability=False, allow_smtputf8=False, test_environment=fake).normalized
        except EmailNotValidError as exc:
            raise ValueError(f"value is not a valid email address: {exc}") from None
        domains = email_domains(role)
        if not any(v.lower().endswith("@" + d) for d in domains):
            raise ValueError(f"{role.value.capitalize()} email must end with {' or '.join('@' + d for d in domains)}")
        return v

    @field_validator("full_name")
    @classmethod
    def visible_name(cls, v: str) -> str:
        # strip() keeps zero-width and control characters, so "​" or "A\nB" would pass as a name.
        v = plain(v)
        if not any(c.isalpha() for c in v) or not all(c.isprintable() or c in "‌‍" for c in v):
            raise ValueError("Name must contain letters and no hidden or control characters")
        return v

    @field_validator("id_number")
    @classmethod
    def id_digits(cls, v: str) -> str:
        return check_id_number(v)

    @field_validator("password")
    @classmethod
    def strong_password(cls, v: str) -> str:
        return check_strength(v)

    @field_validator("initials")
    @classmethod
    def faculty_initials(cls, v: str | None, info: ValidationInfo) -> str | None:
        if info.data.get("role") != Role.faculty:
            return None
        v = (v or "").strip().upper()  # "mmr" and "MMR" are the same initials
        if not v:
            raise ValueError("Faculty must give their initials")
        if not (len(v) <= MAX_INITIALS and v.isascii() and v.isalpha()):
            raise ValueError(f"Initials must be 1 to {MAX_INITIALS} letters")
        return v


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    # plain str: stored emails were validated on input; re-validating rejects seeded .test domains
    email: str
    id_number: str
    full_name: str
    first_name: str
    monogram: str
    initials: str | None
    role: Role
    approved: bool
    tools: list[str]
    deletion_pending: bool
    phase: Phase | None  # students only
    restart_pending: bool
    # The account's own scheduled deletion, if any, and the limits every delete form uses.
    deletion_executes_at: datetime | None  # None until the coordinator approves
    deletion_reason: str | None
    deletion_days: int = DELETION_DAYS
    min_reason_chars: int = MIN_REASON_CHARS
    max_reason_chars: int = MAX_REASON_CHARS

    # The owner's own deletion, as the Account page words it: asked and waiting, or approved by the coordinator.
    # None with no deletion pending.
    @computed_field
    @property
    def deletion_state(self) -> Literal["requested", "approved"] | None:
        if not self.deletion_pending:
            return None
        return "requested" if self.deletion_executes_at is None else "approved"


class VerifyEmailIn(BaseModel):
    """The sign-up's own ID and password, so only who registered can verify (or guess codes), under login's limits."""

    model_config = ConfigDict(extra="forbid")

    id_number: str = Field(max_length=32)
    password: str = Field(max_length=1024)
    code: str = Field(pattern=CODE_PATTERN)


class ResendCodeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_number: str = Field(max_length=32)
    password: str = Field(max_length=1024)


class PasswordChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(max_length=1024)
    new_password: str = Field(min_length=MIN_PASSWORD, max_length=MAX_PASSWORD)

    @field_validator("new_password")
    @classmethod
    def strong_password(cls, v: str) -> str:
        return check_strength(v)


class PasswordResetRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_number: str = Field(max_length=32)

    # Format only, so a typo is reported instead of silently emailing nobody; says nothing about which IDs exist.
    @field_validator("id_number")
    @classmethod
    def id_digits(cls, v: str) -> str:
        return check_id_number(v)


class PasswordResetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_number: str = Field(max_length=32)
    code: str = Field(pattern=CODE_PATTERN)
    new_password: str = Field(min_length=MIN_PASSWORD, max_length=MAX_PASSWORD)

    @field_validator("new_password")
    @classmethod
    def strong_password(cls, v: str) -> str:
        return check_strength(v)


class DeletionRequestOut(UserOut):
    deletion_requested_at: datetime

    # Waiting: approve or reject. Approved: it runs by itself on its date, so the coordinator can only cancel it.
    @computed_field
    @property
    def can_approve(self) -> bool:
        return self.deletion_state == "requested"


class RestartRequestOut(UserOut):
    restart_requested_at: datetime
    can_approve: bool = True  # listed only while waiting for a decision


class Token(BaseModel):
    access_token: str | None  # None for the app's own page, which signs in with the HttpOnly session cookie only
    token_type: str = "bearer"
