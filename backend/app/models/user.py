import enum
from datetime import datetime, timedelta

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, Text, false, func, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.milestone import Phase


class Role(str, enum.Enum):
    student = "student"
    # A faculty member can be a supervisor and a panel member; that is decided
    # per group / per defense, not by the account role.
    faculty = "faculty"
    coordinator = "coordinator"


# Pages each role can open; the frontend shows exactly these in nav and dashboard.
# The coordinator has no "account" tool: that account can never be deleted.
ROLE_TOOLS = {
    Role.student: ["thesis", "teammates", "suggestions", "proposal", "review", "deadlines", "extensions", "meetings", "work_log", "rubrics", "expenses", "novelty", "account"],
    Role.faculty: ["theses", "review", "deadlines", "extensions", "meetings", "work_log", "rubrics", "expenses", "novelty", "research_profile", "account"],
    # Semesters (deadlines and the rollover) and accounts only: the coordinator never sees individual theses.
    Role.coordinator: ["deadlines", "extensions", "rubrics", "accounts", "deletion_requests", "restart_requests", "allocation", "expense_budget", "novelty", "suggestions"],
}

# University ID numbers and emailed codes (sign-up, password reset) are this many digits.
ID_DIGITS = 8
CODE_DIGITS = 6

# A sign-up must verify its email within this long of registering, else it lapses and its email and ID are free again.
# Fixed from registering, so asking for new codes can't keep it alive (or keep guessing) forever.
VERIFY_WINDOW = timedelta(minutes=30)
VERIFY_MINUTES = VERIFY_WINDOW // timedelta(minutes=1)
# A waiting sign-up can't be replaced by someone else's for this long, so its owner has time to enter the code before
# anyone can knock it out by registering the same ID, email or initials. Its own password replaces it at once (a typo).
SIGNUP_HOLD = timedelta(minutes=10)
SIGNUP_HOLD_MINUTES = SIGNUP_HOLD // timedelta(minutes=1)
# Wrong codes a sign-up may enter in all; then it waits out VERIFY_WINDOW. A CODE_DIGITS code allows 1 in 100,000 odds.
MAX_WRONG_CODES = 10
# A new code can be asked for this long after the last one.
RESEND_AFTER = timedelta(seconds=60)
# A forgot-password code works this long after it is sent.
RESET_WINDOW = timedelta(minutes=30)
RESET_MINUTES = RESET_WINDOW // timedelta(minutes=1)
# Wrong reset codes (MAX_WRONG_CODES) count across codes and only start over this long after the latest code was sent,
# so asking for new codes can't buy more guesses: at most MAX_WRONG_CODES a day per account.
RESET_LOCKOUT = timedelta(days=1)
# A delete the account owner asks for (or a proposal version) waits this long once approved; only the coordinator can cancel it.
# The coordinator's own account deletes run at once.
DELETION_DELAY = timedelta(days=7)
DELETION_DAYS = DELETION_DELAY.days


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    # 8-digit university ID; this is what users log in with.
    id_number: Mapped[str] = mapped_column(String(8), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(255))
    # Faculty only, e.g. "MMR"; uppercase letters, unique among faculty.
    initials: Mapped[str | None] = mapped_column(String(10), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    # Part of every token's stamp (security.session_stamp); logging out bumps it, ending all of this person's sessions.
    session_epoch: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    role: Mapped[Role] = mapped_column(Enum(Role, name="role"))
    # Sign-ups start unapproved and are approved the moment they enter their emailed code.
    approved: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Sign-up email verification: the code goes to the email, and entering it approves the account.
    # Accounts made any other way (coordinator, seed) are verified when made.
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verification_code_hash: Mapped[str | None] = mapped_column(String(64))  # the latest code only; see auth_service
    verification_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verification_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # wrong codes, in all
    # Forgot password: the latest emailed reset code (keyed hash), when it was sent, and wrong codes since the window began.
    reset_code_hash: Mapped[str | None] = mapped_column(String(64))
    reset_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reset_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Set when the account owner asks for its deletion.
    deletion_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when the coordinator approves: only then does the DELETION_DELAY clock start.
    deletion_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deletion_reason: Mapped[str | None] = mapped_column(Text)

    # Students only. The current thesis group (pending or active); faculty are linked from the thesis row instead.
    thesis_id: Mapped[int | None] = mapped_column(ForeignKey("theses.id", ondelete="SET NULL", use_alter=True, name="users_thesis_id_fkey"))
    # A frozen student asked the coordinator to restart at P1.
    restart_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The coordinator approved the restart; the next semester rollover puts them back at P1, fresh.
    restart_approved: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # F14 email settings: off keeps the in-app bell only.
    email_notifications: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    # post_update: users and theses point at each other, so this link is written in a second UPDATE.
    thesis = relationship("Thesis", foreign_keys=[thesis_id], post_update=True)

    @property
    def phase(self) -> Phase | None:
        """Students only: their thesis group's current phase. None without a live thesis, or once it is completed."""
        t = self.thesis
        return t.phase if t is not None and t.status.value in ("pending", "formed", "active") else None

    @property
    def tools(self) -> list[str]:
        return ROLE_TOOLS[self.role]

    @property
    def first_name(self) -> str:
        return (self.full_name.split() or [""])[0]

    @property
    def monogram(self) -> str:
        # Avatar letters, e.g. "Ada Byron King" -> "AB".
        return "".join(p[0] for p in self.full_name.split()[:2]).upper()

    @property
    def request_expires_at(self) -> datetime:
        """Unapproved (so unverified) sign-ups only: when the request lapses, VERIFY_WINDOW from registering."""
        return self.created_at + VERIFY_WINDOW

    @property
    def restart_pending(self) -> bool:
        return self.restart_requested_at is not None

    @property
    def deletion_pending(self) -> bool:
        return self.deletion_requested_at is not None

    @property
    def deletion_executes_at(self) -> datetime | None:
        return self.deletion_approved_at and self.deletion_approved_at + DELETION_DELAY
