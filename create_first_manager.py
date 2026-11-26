from getpass import getpass

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from database import SessionLocal
from model import AuditEvent, User, UserRole
from security import hash_password


# ============================================================
# FIRST MANAGER SETUP
# Run manually from the terminal.
# This is not a public registration endpoint.
# ============================================================

def create_first_manager() -> None:
    print("First manager account setup")
    print("---------------------------")

    # Validate the manager's name.
    full_name = input("Full name: ").strip()

    if not 2 <= len(full_name) <= 150:
        print("Full name must contain 2 to 150 characters.")
        return

    # Validate and normalize the email.
    entered_email = input("Email: ").strip().lower()

    try:
        email = str(
            TypeAdapter(EmailStr).validate_python(entered_email)
        ).lower()
    except ValidationError:
        print("Please enter a valid email address.")
        return

    if len(email) > 254:
        print("Email cannot exceed 254 characters.")
        return

    # Password input is hidden in the terminal.
    # Do not strip passwords: spaces may be intentional.
    password = getpass("Password: ")
    confirmation = getpass("Confirm password: ")

    if not 15 <= len(password) <= 128:
        print("Use a password containing 15 to 128 characters.")
        return

    if password != confirmation:
        print("Passwords do not match.")
        return

    # Hash before opening the database transaction.
    stored_hash = hash_password(password)

    try:
        with SessionLocal() as db:
            with db.begin():
                # Prevent two simultaneous setup runs from both
                # creating a first manager.
                # The lock is released when the transaction ends.
                db.execute(
                    text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE")
                )

                existing_manager = db.scalar(
                    select(User.id)
                    .where(User.role == UserRole.admin_manager)
                    .limit(1)
                )

                if existing_manager is not None:
                    print(
                        "A manager account already exists. "
                        "This setup script cannot create another."
                    )
                    return

                existing_user = db.scalar(
                    select(User.id).where(User.email == email)
                )

                if existing_user is not None:
                    print(
                        "This email already belongs to an account. "
                        "No account was changed."
                    )
                    return

                manager = User(
                    full_name=full_name,
                    email=email,
                    password_hash=stored_hash,
                    role=UserRole.admin_manager,
                    seniority=None,
                    specialty_id=None,
                    is_active=True,
                )

                db.add(manager)

                # Send the INSERT inside the transaction so
                # PostgreSQL assigns the new user's ID.
                db.flush()
                manager_id = manager.id

                # Record the setup without storing password data.
                db.add(
                    AuditEvent(
                        actor_id=None,
                        action="first_manager_created",
                        record_type="user",
                        record_id=manager_id,
                        change_summary={
                            "source": "local_setup_script",
                            "role": UserRole.admin_manager.value,
                        },
                    )
                )

            # Reaching here means the transaction committed.
            print("\nManager account created successfully.")
            print(f"User ID: {manager_id}")
            print(f"Name: {full_name}")
            print(f"Email: {email}")
            print(f"Role: {UserRole.admin_manager.value}")
            print("Active: True")

    except IntegrityError:
        print(
            "Account creation failed because of a database "
            "constraint. No partial account was saved."
        )

    except SQLAlchemyError:
        print(
            "Database operation failed. Check your connection "
            "and migration status before retrying."
        )


if __name__ == "__main__":
    try:
        create_first_manager()
    except (KeyboardInterrupt, EOFError):
        print("\nSetup cancelled.")