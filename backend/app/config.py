from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.passwords import check_strength


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", str_min_length=1)

    # Secrets have no defaults: they must come from the environment / .env.
    database_url: str
    # A short secret can be brute-forced offline from any token, letting someone forge a coordinator login.
    jwt_secret: str = Field(min_length=32)
    # The one coordinator (admin) account. There is no coordinator sign-up.
    admin_name: str
    admin_email: str
    admin_id_number: str
    # Same rules as sign-up: login guessing is only rate-limited, so a weak coordinator password is the easiest way in.
    admin_password: str
    # Password for the dev accounts made by app.seed. Only the seed script needs it.
    seed_password: str | None = None
    # Rate-limit counters (app.rate_limit). Not a secret: Redis has no host port.
    redis_url: str = "redis://redis:6379/0"
    # Virus scanner for uploads (app.virus_scan). Not a secret: clamd has no host port.
    clamav_host: str = "clamav"
    clamav_port: int = 3310
    # Notification emails (F14) over SMTP (STARTTLS). Each email tries the primary server, then the backup.
    # E.g. Gmail with an app password as primary and Brevo's free SMTP relay as backup.
    # Without SMTP_HOST no email is sent; the bell still has every alert.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    # From address; defaults to the user. Gmail needs its own address (or an alias); Brevo a sender verified there.
    smtp_sender: str | None = None
    smtp_backup_host: str | None = None
    smtp_backup_port: int = 587
    smtp_backup_user: str | None = None
    smtp_backup_password: str | None = None
    smtp_backup_sender: str | None = None
    # Fake mail for testing: a mail catcher (Mailpit in docker-compose) that keeps every email it gets and sends none on.
    # Set, it lets sign-up take the fake domains (schemas.user.TEST_EMAIL_DOMAINS), and every email to a .test address
    # goes here instead of the SMTP servers above. Unset, .test addresses get no email at all.
    fake_mail_host: str | None = None
    fake_mail_port: int = 1025
    # Where users open the app; emails link here. Not a secret.
    app_url: str = "http://localhost:5174"
    jwt_expire_minutes: int = 60 * 24
    upload_dir: str = "uploads"
    max_upload_mb: int = 20
    # Optional. OpenAlex answers faster and more reliably when it can see a contact address (its "polite pool").
    # Not a secret, but it names a person: leave it unset in shared demos.
    openalex_mailto: str | None = None

    @field_validator("admin_id_number")
    @classmethod
    def eight_digit_admin_id(cls, v: str) -> str:
        # Same rule as sign-up: the login form only takes 8 digits, so any other ID locks the coordinator out.
        if not (len(v) == 8 and v.isascii() and v.isdigit()):
            raise ValueError("ADMIN_ID_NUMBER must be exactly 8 digits")
        return v

    @field_validator("admin_password")
    @classmethod
    def strong_admin_password(cls, v: str) -> str:
        return check_strength(v)


settings = Settings()
