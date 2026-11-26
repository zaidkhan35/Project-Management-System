from app.integrations.email import EmailSendError, send_email
from config import settings


# ============================================================
# MANUAL EMAIL TEST
#
# Sends one email to the configured sender's own inbox.
# Does not create notifications or change database records.
# ============================================================

def main() -> int:
    if not settings.email_enabled:
        print("Email delivery is disabled.")
        print("Set EMAIL_ENABLED=true in .env, then run again.")
        return 1

    recipient = settings.smtp_from_email

    if not recipient:
        print("Set SMTP_FROM_EMAIL in .env before testing.")
        return 1

    print(f"This test will send one email to: {recipient}")

    confirmation = input("Type SEND to continue: ").strip()

    if confirmation != "SEND":
        print("Test cancelled. No email was sent.")
        return 0

    try:
        message_id = send_email(
            to_email=recipient,
            subject="Office PMS — Email Connection Test",
            body=(
                "This is a test email from your Office "
                "Project Management System.\n\n"
                "If you received this message, the application "
                "successfully sent an email through your "
                "configured SMTP provider.\n\n"
                "No employee reminders were sent by this test."
            ),
        )

    except EmailSendError as exc:
        print(f"Email test failed: {exc}")

        if exc.delivery_unknown:
            print(
                "The server may have accepted the message. "
                "Check your inbox and Sent folder before retrying."
            )
        elif exc.retryable:
            print("This may be temporary. Try again later.")
        else:
            print("Check your email configuration before retrying.")

        return 1

    print("The SMTP server accepted the email.")
    print(f"Message-ID: {message_id}")
    print("Check your inbox and Spam folder to confirm delivery.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())