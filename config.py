from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


# Folder containing config.py and .env.
BASE_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    # ---------------- Application ----------------

    app_name: str = "Office Project Management System"
    app_timezone: str = "Asia/Karachi"

    # ---------------- Database ----------------

    db_host: str = "localhost"
    db_port: int = Field(default=5432, ge=1, le=65535)

    db_name: str = Field(min_length=1)
    db_user: str = Field(min_length=1)

    # Hide the password from the Settings representation.
    db_password: str = Field(min_length=1, repr=False)

    # SQL logging is disabled by default.
    db_echo: bool = False

    # ---------------- Authentication ----------------

    # A login session expires after this many hours.
    session_expire_hours: int = Field(
        default=8,
        ge=1,
        le=24,
    )

    # Name of the browser cookie holding the session token.
    session_cookie_name: str = Field(
        default="office_pms_session",
        min_length=1,
    )

    # True requires HTTPS.
    # Use False only for local HTTP development.
    session_cookie_secure: bool = True

    # ---------------- Password Reset ----------------

    # Reset links expire after 30 minutes by default.
    # Allowed range: 5 minutes to 1 hour.
    password_reset_expire_minutes: int = Field(
        default=30,
        ge=5,
        le=60,
    )
        # Frontend page where the employee enters a new password.
    # Set this to your deployed HTTPS URL in production.
    password_reset_url: str = (
        "http://localhost:5173/reset-password"
    )

    # ---------------- Account Invitations ----------------

    # Invitations expire after 24 hours by default.
    # Allowed range: 1 hour to 7 days.
    invitation_expire_hours: int = Field(
        default=24,
        ge=1,
        le=168,
    )

    # Temporary: return invitation tokens for local testing.
    # Keep False in production.
    invitation_local_testing: bool = False

    # Frontend page where employees set their first password.
    # Use the deployed HTTPS URL in production.
    # The invitation email helper validates this URL before use.
    invitation_accept_url: str = (
        "http://localhost:5173/accept-invitation"
    )

    # ---------------- Email ----------------

    email_enabled: bool = False

    smtp_host: str = "smtp.gmail.com"

    smtp_port: int = Field(
        default=587,
        ge=1,
        le=65535,
    )

    smtp_username: str = Field(
        default="",
        repr=False,
    )

    # Gmail app password, not your normal Gmail password.
    smtp_password: str = Field(
        default="",
        repr=False,
    )

    smtp_from_email: str = ""
    smtp_from_name: str = "Office Project Management System"

    # Port 587 uses STARTTLS.
    smtp_starttls: bool = True

    smtp_timeout_seconds: int = Field(
        default=20,
        ge=1,
        le=120,
    )

    # ---------------- Email Delivery Worker ----------------

    # Maximum reserved processing attempts per job.
    # A claimed attempt may be skipped before SMTP sending.
    email_max_attempts: int = Field(
        default=3,
        ge=1,
        le=10,
    )

    # Base delay for retrying temporary failures.
    email_retry_base_seconds: int = Field(
        default=60,
        ge=10,
        le=3600,
    )

    # Maximum jobs claimed in one worker pass.
    email_worker_batch_size: int = Field(
        default=10,
        ge=1,
        le=100,
    )

    # Expiration of a worker's job claim.
    # Expiry alone must not trigger automatic resending.
    email_job_lease_seconds: int = Field(
        default=300,
        ge=60,
        le=3600,
    )

    # ---------------- Read .env ----------------

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()