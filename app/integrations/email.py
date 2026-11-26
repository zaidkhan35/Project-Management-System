import re
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime, formataddr, make_msgid

from email_validator import EmailNotValidError, validate_email

from config import settings


# ============================================================
# SAFE EMAIL ERROR
#
# retryable:
# A temporary failure where a later attempt may succeed.
#
# delivery_unknown:
# The connection failed during sending. The server might
# already have accepted the message. Do not blindly retry.
#
# Error messages never include passwords or raw server replies.
# ============================================================

class EmailSendError(Exception):
    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        delivery_unknown: bool = False,
    ):
        super().__init__(message)

        self.retryable = retryable
        self.delivery_unknown = delivery_unknown


# ============================================================
# SEND ONE PLAIN-TEXT EMAIL
#
# Returns the Message-ID after SMTP acceptance.
# Acceptance does not guarantee delivery to the inbox.
#
# Does not update database records or retry automatically.
# ============================================================

def send_email(
    to_email: str,
    subject: str,
    body: str,
    message_id: str | None = None,
) -> str:
    if not settings.email_enabled:
        raise EmailSendError("Email delivery is disabled")

    if not settings.smtp_starttls:
        raise EmailSendError(
            "This email integration requires STARTTLS"
        )

    if settings.smtp_port == 465:
        raise EmailSendError(
            "Use a STARTTLS port, such as 587, "
            "not implicit-TLS port 465"
        )

    if not all((
        settings.smtp_host.strip(),
        settings.smtp_username.strip(),
        settings.smtp_password,
        settings.smtp_from_email.strip(),
    )):
        raise EmailSendError("SMTP configuration is incomplete")

    if not subject.strip() or any(
        character in subject for character in "\r\n"
    ):
        raise EmailSendError(
            "Email subject must be nonempty and contain no newlines"
        )

    if any(
        character in settings.smtp_from_name
        for character in "\r\n"
    ):
        raise EmailSendError(
            "Sender name must not contain newlines"
        )

    if not body.strip():
        raise EmailSendError("Email body cannot be empty")

    # Validate addresses without making DNS requests.
    # This version uses ASCII mailbox addresses.
    try:
        sender = validate_email(
            settings.smtp_from_email,
            check_deliverability=False,
            allow_smtputf8=False,
        ).ascii_email

        recipient = validate_email(
            to_email,
            check_deliverability=False,
            allow_smtputf8=False,
        ).ascii_email

    except EmailNotValidError:
        raise EmailSendError(
            "Sender or recipient email address is invalid"
        ) from None

    # Reusing a Message-ID does not guarantee
    # provider-side deduplication.
    if message_id is None:
        message_id = make_msgid(
            domain=sender.rsplit("@", 1)[1]
        )

    elif re.fullmatch(
        r"<[A-Za-z0-9._-]+@[A-Za-z0-9.-]+>",
        message_id,
    ) is None:
        raise EmailSendError("Message ID has an invalid format")

    message = EmailMessage()

    message["From"] = formataddr((
        settings.smtp_from_name,
        sender,
    ))
    message["To"] = recipient
    message["Subject"] = subject
    message["Date"] = format_datetime(
        datetime.now(timezone.utc)
    )
    message["Message-ID"] = message_id

    message.set_content(body)

    client = None
    sending_started = False

    try:
        # Supply the hostname during initialization.
        # SMTP connects automatically and retains the hostname
        # needed for TLS certificate verification.
        client = smtplib.SMTP(
            host=settings.smtp_host.strip(),
            port=settings.smtp_port,
            timeout=settings.smtp_timeout_seconds,
        )

        client.ehlo()

        # Keep certificate and hostname verification enabled.
        client.starttls(
            context=ssl.create_default_context()
        )

        client.ehlo()

        # Authentication happens only after TLS succeeds.
        client.login(
            settings.smtp_username,
            settings.smtp_password,
        )

        sending_started = True

        refused = client.send_message(
            message,
            from_addr=sender,
            to_addrs=[recipient],
        )

        if refused:
            codes = [
                result[0]
                for result in refused.values()
            ]

            raise EmailSendError(
                "SMTP server rejected the recipient",
                retryable=all(
                    400 <= code < 500
                    for code in codes
                ),
            )

        return message_id

    except smtplib.SMTPAuthenticationError as exc:
        raise EmailSendError(
            "SMTP authentication failed; check the sender configuration",
            retryable=400 <= exc.smtp_code < 500,
        ) from None

    except smtplib.SMTPRecipientsRefused as exc:
        codes = [
            result[0]
            for result in exc.recipients.values()
        ]

        raise EmailSendError(
            "SMTP server rejected the recipient",
            retryable=bool(codes) and all(
                400 <= code < 500
                for code in codes
            ),
        ) from None

    except smtplib.SMTPNotSupportedError:
        raise EmailSendError(
            "SMTP server does not support the required secure sending features"
        ) from None

    except smtplib.SMTPResponseException as exc:
        raise EmailSendError(
            f"SMTP server rejected the operation (code {exc.smtp_code})",
            retryable=400 <= exc.smtp_code < 500,
        ) from None

    except ssl.SSLCertVerificationError:
        raise EmailSendError(
            "SMTP TLS certificate verification failed"
        ) from None

    except (smtplib.SMTPException, OSError):
        if sending_started:
            explanation = (
                "SMTP connection failed; delivery status is unknown"
            )
        else:
            explanation = (
                "Could not establish an authenticated SMTP connection"
            )

        raise EmailSendError(
            explanation,
            retryable=not sending_started,
            delivery_unknown=sending_started,
        ) from None

    except UnicodeError:
        raise EmailSendError(
            "SMTP credentials or message encoding are invalid"
        ) from None

    finally:
        if client is not None:
            # Cleanup must not turn an accepted email
            # into a reported sending failure.
            try:
                client.close()
            except OSError:
                pass