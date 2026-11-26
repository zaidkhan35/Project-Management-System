from datetime import datetime, timezone
from getpass import getpass

from sqlalchemy import select, text, update
from sqlalchemy.exc import SQLAlchemyError

from config import settings
from database import SessionLocal
from model import (
    AuditEvent,
    AuthSession,
    PasswordResetToken,
    User,
    UserRole,
)
from security import hash_password


EXPECTED_DATABASE = "office_pms"


def verify_database(db) -> None:
    if settings.db_name != EXPECTED_DATABASE:
        raise RuntimeError(
            "This script requires DB_NAME=office_pms."
        )

    actual_database = db.scalar(
        text("SELECT current_database()")
    )

    if actual_database != EXPECTED_DATABASE:
        raise RuntimeError(
            "Connected to the wrong database. Nothing was changed."
        )


def reset_manager_password() -> None:
    print("Local manager password recovery")
    print("--------------------------------")

    # Read account identifiers without changing anything.
    with SessionLocal() as db:
        verify_database(db)

        managers = db.execute(
            select(
                User.id,
                User.full_name,
                User.email,
                User.is_active,
            )
            .where(
                User.role == UserRole.admin_manager
            )
            .order_by(User.id)
        ).all()

    if not managers:
        print("No manager account exists in office_pms.")
        return

    print("\nManager accounts:")

    for manager in managers:
        state = "Active" if manager.is_active else "Inactive"

        print(
            f"ID: {manager.id} | "
            f"{manager.full_name} | "
            f"{manager.email} | "
            f"{state}"
        )

    entered_id = input(
        "\nEnter the manager ID to reset: "
    ).strip()

    if not entered_id.isdecimal():
        print("Enter a valid numeric manager ID.")
        return

    manager_id = int(entered_id)

    selected = next(
        (
            manager
            for manager in managers
            if manager.id == manager_id
        ),
        None,
    )

    if selected is None:
        print("That ID is not one of the listed managers.")
        return

    if not selected.is_active:
        print(
            "This manager is inactive. "
            "Password recovery will not reactivate the account."
        )
        return

    password = getpass("\nNew password: ")
    confirmation = getpass("Confirm new password: ")

    if not 15 <= len(password) <= 128:
        print("Password must contain 15 to 128 characters.")
        return

    if not password.strip():
        print("Password cannot contain only spaces.")
        return

    if password != confirmation:
        print("Passwords do not match. Nothing was changed.")
        return

    print(
        f"\nAccount: {selected.full_name} "
        f"({selected.email})"
    )

    confirmation_text = input(
        "Type RESET to save the new password: "
    ).strip()

    if confirmation_text != "RESET":
        print("Cancelled. Nothing was changed.")
        return

    # Hash before opening the write transaction.
    password_hash = hash_password(password)

    with SessionLocal() as db:
        with db.begin():
            verify_database(db)

            # Serialize with other account changes.
            manager = db.scalar(
                select(User)
                .where(User.id == manager_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )

            if (
                manager is None
                or manager.role != UserRole.admin_manager
                or not manager.is_active
            ):
                raise RuntimeError(
                    "The manager account changed or is unavailable. "
                    "Nothing was changed."
                )

            now = datetime.now(timezone.utc)

            manager.password_hash = password_hash

            # Existing browser sessions must log in again.
            db.execute(
                update(AuthSession)
                .where(
                    AuthSession.user_id == manager.id,
                    AuthSession.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )

            # Previously issued reset links must not remain usable.
            db.execute(
                update(PasswordResetToken)
                .where(
                    PasswordResetToken.user_id == manager.id,
                    PasswordResetToken.used_at.is_(None),
                )
                .values(used_at=now)
            )

            db.add(
                AuditEvent(
                    actor_id=None,
                    action="manager_password_reset_locally",
                    record_type="user",
                    record_id=manager.id,
                    change_summary={
                        "source": "local_recovery_script",
                        "sessions_revoked": True,
                        "reset_links_invalidated": True,
                    },
                )
            )

            login_email = manager.email

        # Transaction committed successfully.

    print("\nPassword reset successfully.")
    print(f"Login email: {login_email}")
    print("Sign in using the new password you entered.")
    print("No email was sent.")


if __name__ == "__main__":
    try:
        reset_manager_password()

    except (KeyboardInterrupt, EOFError):
        print("\nRecovery interrupted.")

    except RuntimeError as exc:
        print(f"\n{exc}")

    except SQLAlchemyError:
        print(
            "\nDatabase operation failed. "
            "Check the database connection and migration status."
        )