"""Notifications (F14): the in-app bell, the same alert by email over SMTP, and deadline reminders.

Features call notify() inside their own transaction, so an alert exists only if the change it reports was saved.
The background loop in main.py sends reminders and waiting emails every minute.
"""
import logging
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr
from html import escape

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models.milestone import MilestoneTemplate
from app.models.notification import EmailOutbox, Notification
from app.models.thesis import Thesis, ThesisStatus
from app.models.user import User
from app.schemas.milestone import DHAKA
from app.schemas.notification import NotificationsOut
from app.services import progress_service

log = logging.getLogger(__name__)

# Closest first: a deadline set 20 hours ahead gets only the 1-day reminder.
REMINDERS = ((timedelta(days=1), "1 day"), (timedelta(days=3), "3 days"))
INBOX_SIZE = 30
MAX_EMAIL_ATTEMPTS = 5
EMAIL_BATCH = 50


def _now() -> datetime:
    return datetime.now(timezone.utc)


def dhaka(at: datetime) -> str:
    return f"{at.astimezone(DHAKA):%d %b %Y, %H:%M} (Dhaka time)"


def notify(db: Session, users, title: str, body: str, link: str | None = None, dedupe_key: str | None = None) -> None:
    """Queue an alert for each user (None and repeats skipped), plus an email for those who keep emails on.
    With dedupe_key, a user who already got that key gets nothing. The caller commits."""
    for user in {u.id: u for u in users if u is not None}.values():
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
    ))
    phase = template.phase.value
    for thesis in theses:
        s = progress_service.thesis_standing(db, thesis)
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
    for thesis in db.scalars(select(Thesis).where(Thesis.status == ThesisStatus.active)):
        s = progress_service.thesis_standing(db, thesis, now)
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


def _message(sender: str, email: str, name: str | None, subject: str, link: str | None = None) -> EmailMessage:
    """One email. Only the subject (the app's own alert title) and the app's own link go in: never user text."""
    url = settings.app_url.rstrip("/") + (link or "/")
    msg = EmailMessage()
    msg["From"] = formataddr(("ThesisFlow", sender))
    msg["To"] = formataddr((name or "", email))
    msg["Subject"] = subject
    msg.set_content(f"{subject}.\n\nOpen ThesisFlow to see the details: {url}")
    msg.add_alternative(
        f'<p>{escape(subject)}.</p><p><a href="{escape(url)}">Open ThesisFlow</a> to see the details.</p>', subtype="html"
    )
    return msg


def email_without_account(db: Session, email: str, name: str, subject: str) -> None:
    """Queue an email for someone with no account to hold an alert (a rejected sign-up). The caller commits."""
    db.add(EmailOutbox(to_email=email, to_name=name, subject=subject[:200]))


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

    def __init__(self, servers: list[_Server]):
        self.servers = servers
        self.open: dict[_Server, smtplib.SMTP] = {}
        self.down: set[_Server] = set()

    def all_down(self) -> bool:
        return len(self.down) == len(self.servers)

    def send(self, email: str, name: str | None, subject: str, link: str | None = None) -> None:
        """Raises the last server's error if no server took it."""
        error: Exception | None = None
        for server in self.servers:
            if server in self.down:
                continue
            try:
                if server not in self.open:
                    self.open[server] = self._connect(server)
                self.open[server].send_message(_message(server.sender, email, name, subject, link))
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
    servers = _servers()
    mailer = _Mailer(servers)
    try:
        for outbox_id in db.scalars(select(EmailOutbox.id).where(waiting).order_by(EmailOutbox.id).limit(EMAIL_BATCH)).all():
            row = db.scalar(select(EmailOutbox).where(EmailOutbox.id == outbox_id, waiting).with_for_update(skip_locked=True))
            if row is None:
                continue  # another run has it, or sent it
            n = row.notification
            if n is not None and not n.user.email_notifications:
                db.delete(row)  # turned emails off after it was queued
            else:
                # Title only: bodies quote what users wrote (comments, titles, notes), and a link there would reach
                # the inbox from ThesisFlow's own sender. Titles are the app's text; the bell has the whole alert.
                to = (row.to_email, row.to_name, row.subject, None) if n is None else (
                    n.user.email, n.user.full_name, n.title, n.link
                )
                try:
                    if servers:
                        mailer.send(*to)
                    else:
                        # Email not set up: the bell still has it. Dropped, so setting it up later sends no backlog.
                        log.info("Email not sent (no SMTP_HOST): %s", to[2])
                    if n is None:
                        db.delete(row)  # sent: keep no address of someone who has no account
                    else:
                        row.sent_at = _now()
                except Exception as exc:  # noqa: BLE001 - no server took it: keep it for the next round
                    if mailer.all_down():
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


def inbox(db: Session, user: User) -> NotificationsOut:
    mine = Notification.user_id == user.id
    return NotificationsOut(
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
