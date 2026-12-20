"""Notifications (F14): the in-app bell, the same alert by email over SMTP, and deadline reminders.

Features call notify() inside their own transaction, so an alert exists only if the change it reports was saved.
The background loop in main.py sends reminders and waiting emails every minute.
"""
import logging
import re
import smtplib
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr
from html import escape

from sqlalchemy import delete, event, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models.milestone import MilestoneTemplate
from app.models.notification import EmailOutbox, Notification
from app.models.thesis import Thesis, ThesisStatus
from app.models.user import Role, User
from app.schemas.milestone import DHAKA
from app.schemas.notification import NotificationsOut
from app.services import expense_service, extension_service, group_service, novelty_service, progress_service, proposal_service, thesis_service

log = logging.getLogger(__name__)

# Closest first: a deadline set 20 hours ahead gets only the 1-day reminder.
REMINDERS = ((timedelta(days=1), "1 day"), (timedelta(days=3), "3 days"))
INBOX_SIZE = 30
MAX_EMAIL_ATTEMPTS = 5
EMAIL_BATCH = 50
# Set by main.py's email loop: wakes it to send at once (a verification code can't wait a minute). None in tests.
on_queued: Callable[[], None] | None = None
# A web address in text users wrote: alert emails show a note in its place (see send_emails). Bare domains too
# ("evil.com/login"), as mail apps turn those into links. Also catches file names like "main.tex": the bell keeps them.
# Dots include the full-width and ideographic ones ("evil。com"), which browsers read as "."; bare IPv4 addresses too.
_LINK = re.compile(
    r"(?:https?://|www[.。．｡])\S+|\b(?:[\w-]+[.。．｡])+[^\W\d_]{2,}\b(?:[/?#:]\S*)?|\b\d{1,3}(?:\.\d{1,3}){3}\b(?:[/?#:]\S*)?",
    re.IGNORECASE,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def dhaka(at: datetime) -> str:
    return f"{at.astimezone(DHAKA):%d %b %Y, %H:%M} (Dhaka time)"


def notify(db: Session, users, title: str, body: str, link: str | None = None, dedupe_key: str | None = None) -> None:
    """Queue an alert for each user (None and repeats skipped), plus an email for those who keep emails on.
    With dedupe_key, a user who already got that key gets nothing. The caller commits."""
    targets = {u.id: u for u in users if u is not None}
    if dedupe_key is not None and targets:
        # Reminders re-run every minute: skip those already sent in one query, not a failed insert per user.
        for got in db.scalars(select(Notification.user_id).where(
            Notification.dedupe_key == dedupe_key, Notification.user_id.in_(targets)
        )):
            del targets[got]
    for user in targets.values():
        n = Notification(user_id=user.id, title=title[:200], body=body, link=link, dedupe_key=dedupe_key)
        if user.email_notifications:
            n.email = EmailOutbox()
        if dedupe_key is None:
            db.add(n)
            continue
        try:
            with db.begin_nested():  # the unique key decides, so two runs at once can't both make it
                db.add(n)
        except IntegrityError:
            pass


def coordinators(db: Session) -> list[User]:
    return list(db.scalars(select(User).where(User.role == Role.coordinator)))


def deletion_requested(db: Session, user: User) -> None:
    notify(
        db, coordinators(db), "Account deletion request",
        f"{user.full_name} asked to delete their account. Reason: {user.deletion_reason}", "/deletion-requests",
    )


def restart_requested(db: Session, user: User) -> None:
    notify(db, coordinators(db), "Restart request", f"{user.full_name} asked to restart at P1.", "/restart-requests")


def thesis_people(thesis: Thesis, but: User | None = None) -> list[User]:
    """Everyone on a thesis (members, supervisor, joined co-supervisor), except `but`, who did the thing."""
    people = [*thesis.members, thesis.supervisor, thesis.co_supervisor if thesis.co_supervisor_joined else None]
    return [u for u in people if u is not None and (but is None or u.id != but.id)]


def deadline_changed(db: Session, template: MilestoneTemplate, new: bool) -> None:
    """Tell the students held to this deadline that it was set or changed. Call after the change is flushed."""
    current = progress_service.current_semester_id(db)
    theses = db.scalars(select(Thesis).where(
        Thesis.status == ThesisStatus.active,
        Thesis.phase == template.phase,
        func.coalesce(Thesis.deadline_semester_id, current) == template.semester_id,
    )).all()
    phase = template.phase.value
    for thesis, s in zip(theses, progress_service.thesis_standings(db, theses).values()):
        if s.due_at is None or not progress_service.held_to(thesis, s.closes_at):
            continue
        # s.due_at, not the template's: an extended group keeps its later date.
        grace = f", then {template.grace_days} grace days at {template.penalty_per_day}% a day" if template.grace_days else ""
        notify(
            db, thesis.members, f"{phase} deadline {'set' if new else 'changed'}",
            f"Your {phase} submission is due {dhaka(s.due_at)}{grace}.", "/deadlines",
        )


def send_reminders(db: Session, now: datetime | None = None) -> None:
    """Remind groups that haven't submitted, 3 days and 1 day before their due date. Each reminder goes out once per
    due date, so a moved deadline gets fresh reminders."""
    now = now or _now()
    theses = db.scalars(select(Thesis).where(Thesis.status == ThesisStatus.active)).all()
    for thesis, s in zip(theses, progress_service.thesis_standings(db, theses, now).values()):
        if s.due_at is None or s.frozen or s.submitted_at or now >= s.due_at or not progress_service.held_to(thesis, s.closes_at):
            continue
        for lead, label in REMINDERS:
            if now >= s.due_at - lead:
                phase = thesis.phase.value
                notify(
                    # "within": a deadline set 2 days ahead gets the 3-day reminder at once.
                    db, thesis.members, f"{phase} is due within {label}",
                    f"Your group hasn't submitted {phase} yet. It is due {dhaka(s.due_at)}.", "/proposal",
                    dedupe_key=f"due:{thesis.id}:{phase}:{s.due_at.isoformat()}:{label}",
                )
                break
    db.commit()


@dataclass(frozen=True)
class _Server:
    host: str
    port: int
    user: str | None
    password: str | None
    sender: str
    tls: bool = True


def is_fake(email: str) -> bool:
    # Reserved for testing (RFC 2606): no real inbox has a .test address.
    return email.lower().endswith(".test")


def _servers() -> list[_Server]:
    """The SMTP servers to use, in order: the primary, then the backup. Empty when email isn't set up."""
    configured = (
        (settings.smtp_host, settings.smtp_port, settings.smtp_user, settings.smtp_password, settings.smtp_sender),
        (settings.smtp_backup_host, settings.smtp_backup_port, settings.smtp_backup_user, settings.smtp_backup_password,
         settings.smtp_backup_sender),
    )
    return [
        _Server(host, port, user, password, sender or user or settings.admin_email)
        for host, port, user, password, sender in configured if host
    ]


def _fake_server() -> _Server | None:
    """The mail catcher for .test addresses (fake mail for testing), if set up. Plain SMTP inside docker, no login."""
    host = settings.fake_mail_host
    return host and _Server(host, settings.fake_mail_port, None, None, "thesisflow@thesisflow.test", tls=False)


def _message(
    sender: str, email: str, name: str | None, subject: str, link: str | None = None, text: str | None = None
) -> EmailMessage:
    """One email: the text (an alert's details, a code) and a link to the app. Text users wrote must have its web
    addresses removed first (_LINK), so the only link in an email is the app's own."""
    url = settings.app_url.rstrip("/") + (link or "/")
    text = text or f"{subject}."
    msg = EmailMessage()
    msg["From"] = formataddr(("ThesisFlow", sender))
    msg["To"] = formataddr((name or "", email))
    msg["Subject"] = subject
    msg.set_content(f"{text}\n\nOpen ThesisFlow: {url}")
    paragraphs = "".join(f"<p>{escape(p)}</p>" for p in text.split("\n\n"))
    msg.add_alternative(f'{paragraphs}<p><a href="{escape(url)}">Open ThesisFlow</a></p>', subtype="html")
    return msg


def email_without_account(
    db: Session, email: str, subject: str, body: str | None = None, expires_at: datetime | None = None,
    replaces: str | None = None,
) -> None:
    """Queue an email for someone with no account to hold an alert: a sign-up's verification code, its rejection or
    expiry. Sent as soon as the caller commits. expires_at: a code's end; not sent by then, it is dropped.
    No recipient name: a sign-up's name is whatever its sender typed, and it would show in the To line of a real
    ThesisFlow email to someone else's address.
    replaces: a subject prefix; this address's unsent emails starting with it are dropped (a new code voids the old)."""
    if replaces:
        db.flush()  # a code queued earlier in this session must be found too
        db.execute(delete(EmailOutbox).where(
            EmailOutbox.notification_id.is_(None), EmailOutbox.sent_at.is_(None),
            EmailOutbox.to_email == email, EmailOutbox.subject.startswith(replaces, autoescape=True),
        ))
    db.add(EmailOutbox(to_email=email, subject=subject[:200], body=body, expires_at=expires_at))
    if on_queued is not None:
        event.listen(db, "after_commit", lambda _: on_queued(), once=True)


def _server_down(exc: Exception) -> bool:
    """Can't connect or log in, or the server says try later: every email would fail the same way."""
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return False  # this email's address
    if isinstance(exc, smtplib.SMTPConnectError):
        return True
    if isinstance(exc, smtplib.SMTPResponseException):
        # Temporary, login refused, or Gmail's daily quota used up (550 5.4.5).
        return 400 <= exc.smtp_code < 500 or exc.smtp_code in (530, 534, 535) or b"5.4.5" in exc.smtp_error
    return isinstance(exc, OSError)  # network, timeout, dropped connection (smtplib errors are OSErrors too)


class _Mailer:
    """Sends over the first server that takes the email, one login per server per round. A server that is down is
    skipped for the rest of the round, so an outage of one costs one try, not one per email."""

    def __init__(self, servers: list[_Server], fake: _Server | None = None):
        self.servers = servers
        self.fake = [fake] if fake else []
        self.open: dict[_Server, smtplib.SMTP] = {}
        self.down: set[_Server] = set()

    def servers_for(self, email: str) -> list[_Server]:
        # A .test address never reaches a real server, whatever is set up: only the mail catcher, or nothing.
        return self.fake if is_fake(email) else self.servers

    def all_down(self, email: str) -> bool:
        return all(s in self.down for s in self.servers_for(email))

    def send(self, email: str, name: str | None, subject: str, link: str | None = None, text: str | None = None) -> None:
        """Raises the last server's error if no server took it."""
        error: Exception | None = None
        for server in self.servers_for(email):
            if server in self.down:
                continue
            try:
                if server not in self.open:
                    self.open[server] = self._connect(server)
                self.open[server].send_message(_message(server.sender, email, name, subject, link, text))
                return
            except Exception as exc:  # noqa: BLE001 - any failure: try the next server
                error = exc
                if _server_down(exc):
                    self.down.add(server)
                    self._close(server)
                log.warning("Email server %s failed, trying the next: %s", server.host, exc)
        raise error or RuntimeError("Every email server is down this round")

    @staticmethod
    def _connect(server: _Server) -> smtplib.SMTP:
        smtp = smtplib.SMTP(server.host, server.port, timeout=10)
        try:
            if server.tls:
                smtp.starttls(context=ssl.create_default_context())
            if server.user:
                smtp.login(server.user, server.password or "")
        except Exception:
            smtp.close()
            raise
        return smtp

    def _close(self, server: _Server) -> None:
        smtp = self.open.pop(server, None)
        if smtp is not None:
            try:
                smtp.quit()
            except Exception:  # noqa: BLE001 - already done with it
                smtp.close()

    def close(self) -> None:
        for server in list(self.open):
            self._close(server)


def send_emails(db: Session) -> None:
    """Send waiting emails, each under its own row lock and committed right after, so two runs never send one twice.
    Each goes over the primary server, or the backup if that fails. An email no server took is tried again next
    round, up to MAX_EMAIL_ATTEMPTS times; if every server is down, the round stops and no email loses a try."""
    # shortcut: a crash between the server accepting and the commit resends that one email; rare enough to accept.
    waiting = (EmailOutbox.sent_at.is_(None)) & (EmailOutbox.attempts < MAX_EMAIL_ATTEMPTS)
    # A direct email no server took in all its tries: keep no address (or code) of someone who has no account.
    # A code past its end is dropped too: sent late it would only fail on the page.
    db.execute(delete(EmailOutbox).where(
        EmailOutbox.notification_id.is_(None),
        (EmailOutbox.attempts >= MAX_EMAIL_ATTEMPTS) | (EmailOutbox.expires_at <= _now()),
    ))
    db.commit()
    mailer = _Mailer(_servers(), _fake_server())
    # Direct emails (sign-up and reset codes, which expire) first: a backlog of alerts must not hold them up.
    first = (EmailOutbox.notification_id.is_(None).desc(), EmailOutbox.id)
    try:
        for outbox_id in db.scalars(select(EmailOutbox.id).where(waiting).order_by(*first).limit(EMAIL_BATCH)).all():
            row = db.scalar(select(EmailOutbox).where(EmailOutbox.id == outbox_id, waiting).with_for_update(skip_locked=True))
            if row is None:
                continue  # another run has it, or sent it
            n = row.notification
            if n is not None and not n.user.email_notifications:
                db.delete(row)  # turned emails off after it was queued
            else:
                # The alert's details, not just its title. Bodies quote what users wrote (comments, notes), so web
                # addresses are removed: a link must not reach the inbox from ThesisFlow's own sender.
                to = (row.to_email, row.to_name, row.subject, None, row.body) if n is None else (
                    n.user.email, n.user.full_name, n.title, n.link,
                    _LINK.sub("[link removed, see ThesisFlow]", n.body) if n.body else None,
                )
                try:
                    if mailer.servers_for(to[0]):
                        mailer.send(*to)
                    else:
                        # Email not set up (or no fake mail for a .test address): the bell still has it. Dropped, so
                        # setting it up later sends no backlog.
                        log.info("Email not sent (no %s): %s", "FAKE_MAIL_HOST" if is_fake(to[0]) else "SMTP_HOST", to[2])
                    if n is None:
                        db.delete(row)  # sent: keep no address of someone who has no account
                    else:
                        row.sent_at = _now()
                except Exception as exc:  # noqa: BLE001 - no server took it: keep it for the next round
                    if mailer.all_down(to[0]):
                        # Not this email's fault: without this, an outage would use up every waiting email's tries.
                        db.rollback()
                        log.warning("Every email server is unavailable, emails wait for the next round: %s", exc)
                        return
                    row.attempts += 1
                    row.last_error = str(exc)[:500]
                    log.warning("Email %s failed (attempt %s): %s", row.id, row.attempts, exc)
            db.commit()
    finally:
        mailer.close()


def waiting(db: Session, user: User) -> dict[str, int]:
    """Open work for the user, per tool, from the live data: unlike an alert, it stays until the work is done."""
    if user.role == Role.faculty:
        counts = {
            "theses": thesis_service.count_requests(db, user) + proposal_service.count_title_changes(db, user),
            "expenses": expense_service.count_pending(db, user),
            "novelty": novelty_service.count_unread(db, user),
            "extensions": extension_service.count_waiting(db, user),
        }
    elif user.role == Role.student:
        counts = {"thesis": group_service.count_invitations(db, user), "novelty": novelty_service.count_unread(db, user)}
    else:
        pending_deletion = (User.deletion_requested_at.is_not(None)) & User.deletion_approved_at.is_(None)
        counts = {
            "deletion_requests": db.scalar(select(func.count(User.id)).where(pending_deletion)),
            "restart_requests": progress_service.count_restarts(db),
        }
    return {tool: n for tool, n in counts.items() if n}


def inbox(db: Session, user: User) -> NotificationsOut:
    mine = Notification.user_id == user.id
    return NotificationsOut(
        waiting=waiting(db, user),
        unread=db.scalar(select(func.count(Notification.id)).where(mine, Notification.read_at.is_(None))),
        items=list(db.scalars(select(Notification).where(mine).order_by(Notification.id.desc()).limit(INBOX_SIZE))),
        email_notifications=user.email_notifications,
    )


def mark_read(db: Session, user: User, notification_id: int | None = None) -> None:
    """One of the user's alerts, or all of them. Someone else's id changes nothing."""
    q = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if notification_id is not None:
        q = q.where(Notification.id == notification_id)
    db.execute(q.values(read_at=_now()))
    db.commit()


def set_email(db: Session, user: User, on: bool) -> None:
    user.email_notifications = on
    db.commit()
