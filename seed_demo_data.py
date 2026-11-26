"""Add an isolated demo dataset to office_pms.

Existing records and passwords are preserved.
Service commits use savepoints inside one outer transaction.
A failure rolls back the entire new dataset.
A completion marker prevents duplicate seed runs.

This script does not send emails.
"""

import os

# Applies only to this script's process.
# Must be set before importing application settings.
os.environ["EMAIL_ENABLED"] = "false"

import inspect
import json
from datetime import datetime, timedelta, timezone
from getpass import getpass
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Response
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from config import settings
from database import engine
from security import hash_password

from model import (
    AuditEvent,
    DeliveryStatus,
    Notification,
    NotificationChannel,
    NotificationDelivery,
    Project,
    ProjectStatus,
    RequirementState,
    ReviewDecision,
    Seniority,
    Specialty,
    User,
    UserRole,
)

from app.schemas.core.specialties import SpecialtyCreate
from app.schemas.core.projects import ProjectCreate, ProjectStatusUpdate
from app.schemas.core.project_memberships import ProjectMembershipCreate
from app.schemas.core.tasks import MainTaskCreate
from app.schemas.core.subtasks import SubtaskCreate
from app.schemas.core.task_progress import TaskProgressCreate
from app.schemas.core.task_submissions import TaskSubmit
from app.schemas.core.task_reviews import TaskReviewCreate
from app.schemas.core.comments import CommentCreate
from app.schemas.core.blockers import BlockerCreate

from app.schemas.daily_reports import (
    DailyReportDraftCreate,
    ReportEntryInput,
)
from app.schemas.report_reviewers import ReportEntryReviewerAssign
from app.schemas.report_reviews import ReportEntryReviewCreate
from app.schemas.leaves import LeaveCreate, LeaveDecision

from app.services.core import (
    specialties,
    projects,
    project_memberships,
    tasks,
    subtasks,
    task_progress,
    task_submissions,
    task_reviews,
    comments,
    blockers,
)
from app.services import (
    daily_reports,
    report_requirements,
    report_reviewers,
    report_submission,
    report_reviews,
    leaves,
)


EXPECTED_DATABASE = "office_pms"
SEED_ACTION = "frontend_demo_v1_created"
DEMO_MANAGER_EMAIL = "demo.manager@example.com"

GROUPS = [
    ("frontend", "Frontend Development", "Ahmad", "Ali"),
    ("backend", "Backend Development", "Yahya", "Bilal"),
    ("design", "UI UX Design", "Sara", "Hina"),
    ("testing", "Software Testing", "Hamza", "Usman"),
]

PROJECT_NAMES = [
    "[DEMO] Office Website",
    "[DEMO] Employee Portal",
    "[DEMO] Next Release",
]


def call_service(db, function, **kwargs):
    """Supply common arguments without changing existing services."""
    parameters = inspect.signature(function).parameters

    kwargs["db"] = db

    if "response" in parameters:
        kwargs["response"] = Response()

    if "x_requested_with" in parameters:
        kwargs["x_requested_with"] = "office-pms"

    return function(**kwargs)


def audit(db, manager, action, record_type, record_id, changes):
    db.add(
        AuditEvent(
            actor_id=manager.id if manager is not None else None,
            action=action,
            record_type=record_type,
            record_id=record_id,
            change_summary=changes,
        )
    )


def create_account(
    db,
    *,
    full_name,
    email,
    password,
    role,
    seniority=None,
    specialty_id=None,
):
    # There is no public direct-account registration endpoint.
    # This local bootstrap creates only new demo accounts.
    user = User(
        full_name=full_name,
        email=email,
        password_hash=hash_password(password),
        role=role,
        seniority=seniority,
        specialty_id=specialty_id,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def populate(db, password):
    now = datetime.now(timezone.utc)
    office_timezone = ZoneInfo(settings.app_timezone)
    today = now.astimezone(office_timezone).date()

    employee_emails = [
        f"demo.{slug}.{level}@example.com"
        for slug, _, _, _ in GROUPS
        for level in ("senior", "junior")
    ]
    specialty_names = [
        f"[DEMO] {label}"
        for _, label, _, _ in GROUPS
    ]

    # Never adopt or overwrite unrelated records with demo names.
    if db.scalar(
        select(User.id)
        .where(User.email.in_(
            employee_emails + [DEMO_MANAGER_EMAIL]
        ))
        .limit(1)
    ) is not None:
        raise RuntimeError(
            "A reserved demo email already exists without the seed marker. "
            "No existing account will be changed."
        )

    if db.scalar(
        select(Specialty.id)
        .where(Specialty.name.in_(specialty_names))
        .limit(1)
    ) is not None:
        raise RuntimeError(
            "A reserved demo specialty already exists. "
            "No existing specialty will be changed."
        )

    if db.scalar(
        select(Project.id)
        .where(Project.name.in_(PROJECT_NAMES))
        .limit(1)
    ) is not None:
        raise RuntimeError(
            "A reserved demo project already exists. "
            "No existing project will be changed."
        )

    manager = db.scalar(
        select(User)
        .where(
            User.role == UserRole.admin_manager,
            User.is_active.is_(True),
            User.password_hash.is_not(None),
            User.password_hash != "",
        )
        .order_by(User.id)
        .limit(1)
    )

    manager_created = False

    if manager is None:
        any_manager = db.scalar(
            select(User.id)
            .where(User.role == UserRole.admin_manager)
            .limit(1)
        )

        if any_manager is not None:
            raise RuntimeError(
                "A manager exists but is inactive or unconfigured. "
                "Restore manager access before seeding."
            )

        manager = create_account(
            db,
            full_name="Demo Office Manager",
            email=DEMO_MANAGER_EMAIL,
            password=password,
            role=UserRole.admin_manager,
        )
        manager_created = True

        audit(
            db, None, "demo_manager_created", "user", manager.id,
            {"source": "seed_demo_data.py"},
        )

    print(f"Using manager: {manager.email}")
    print("Creating demo employees and specialties...")

    pairs = []
    employees = []

    for slug, label, senior_name, junior_name in GROUPS:
        specialty = call_service(
            db,
            specialties.create_specialty,
            data=SpecialtyCreate(name=f"[DEMO] {label}"),
            current_manager=manager,
        )

        pair = []

        for level, name in (
            (Seniority.senior, senior_name),
            (Seniority.junior, junior_name),
        ):
            employee = create_account(
                db,
                full_name=f"Demo {name}",
                email=f"demo.{slug}.{level.value}@example.com",
                password=password,
                role=UserRole.employee,
                seniority=level,
                specialty_id=specialty.id,
            )

            audit(
                db, manager, "demo_employee_created", "user",
                employee.id,
                {"source": "seed_demo_data.py"},
            )

            pair.append(employee)
            employees.append(employee)

        pairs.append(pair)

    db.flush()

    print("Creating projects and memberships...")
    created_projects = []

    for index, name in enumerate(PROJECT_NAMES):
        project = call_service(
            db,
            projects.create_project,
            data=ProjectCreate(
                name=name,
                description="Demo project for frontend workflow testing.",
                start_date=today,
                target_end_date=today + timedelta(days=21),
            ),
            current_manager=manager,
        )

        if index < 2:
            project = call_service(
                db,
                projects.change_project_status,
                project_id=project.id,
                data=ProjectStatusUpdate(status=ProjectStatus.active),
                current_manager=manager,
            )

            for employee in employees:
                call_service(
                    db,
                    project_memberships.add_project_member,
                    project_id=project.id,
                    data=ProjectMembershipCreate(user_id=employee.id),
                    current_manager=manager,
                )

        created_projects.append(project)

    print("Creating tasks, progress, and submissions...")
    main_tasks = []
    child_tasks = []

    for index, (senior, junior) in enumerate(pairs):
        project = created_projects[index % 2]
        label = GROUPS[index][1]

        main_task = call_service(
            db,
            tasks.create_main_task,
            project_id=project.id,
            data=MainTaskCreate(
                title=f"[DEMO] {label} delivery",
                description="Main work package for frontend testing.",
                assignee_id=senior.id,
                due_at=now + timedelta(days=14),
            ),
            current_manager=manager,
        )

        child = call_service(
            db,
            subtasks.create_subtask,
            parent_task_id=main_task.id,
            data=SubtaskCreate(
                title=f"[DEMO] {label} supporting work",
                description="Junior work reviewed by the assigned senior.",
                assignee_id=junior.id,
                due_at=now + timedelta(days=10),
            ),
            current_user=senior,
        )

        # First junior completes work; second awaits review.
        # The others have in-progress and not-started work.
        child_percent = [100, 100, 35, 0][index]

        if child_percent:
            call_service(
                db,
                task_progress.update_task_progress,
                task_id=child.id,
                data=TaskProgressCreate(
                    progress_percent=child_percent,
                    reason="Demo progress update.",
                ),
                current_user=junior,
            )

        if index in (0, 1):
            submission = call_service(
                db,
                task_submissions.submit_task,
                task_id=child.id,
                data=TaskSubmit(
                    submission_note="Demo work is ready for review."
                ),
                current_user=junior,
            )

            if index == 0:
                call_service(
                    db,
                    task_reviews.review_task_submission,
                    submission_id=submission.id,
                    data=TaskReviewCreate(
                        decision=ReviewDecision.approved,
                        feedback="Demo work approved.",
                    ),
                    current_user=senior,
                )

        main_percent = [100, 50, 25, 0][index]

        if main_percent:
            call_service(
                db,
                task_progress.update_task_progress,
                task_id=main_task.id,
                data=TaskProgressCreate(
                    progress_percent=main_percent,
                    reason="Demo main-task progress.",
                ),
                current_user=senior,
            )

        if index == 0:
            call_service(
                db,
                task_submissions.submit_task,
                task_id=main_task.id,
                data=TaskSubmit(
                    submission_note="Demo main task and subtask completed."
                ),
                current_user=senior,
            )

        main_tasks.append(main_task)
        child_tasks.append(child)

    print("Creating comments and a blocker...")

    for project in created_projects[:2]:
        call_service(
            db,
            comments.create_project_comment,
            project_id=project.id,
            data=CommentCreate(
                body="Demo discussion: share updates and questions here."
            ),
            current_user=manager,
        )

    call_service(
        db,
        comments.create_task_comment,
        task_id=main_tasks[1].id,
        data=CommentCreate(
            body="Demo update: implementation is progressing."
        ),
        current_user=pairs[1][0],
    )

    call_service(
        db,
        blockers.create_project_blocker,
        project_id=created_projects[1].id,
        data=BlockerCreate(
            description="Demo blocker: waiting for sample content.",
            responsible_user_id=pairs[1][0].id,
        ),
        current_manager=manager,
    )

    print("Creating reporting requirements and sample reports...")
    report_count = 0
    skipped_reports = 0

    for index, (senior, junior) in enumerate(pairs):
        project = created_projects[index % 2]

        for employee in (senior, junior):
            requirement = report_requirements.ensure_today_report_requirement(
                db=db,
                user_id=employee.id,
                current_manager=manager,
            )

            # Respect weekends, holidays, and reporting exemptions.
            if requirement.requirement_state != RequirementState.required:
                skipped_reports += 1
                continue

            draft = daily_reports.create_daily_report_draft(
                db=db,
                requirement_id=requirement.id,
                data=DailyReportDraftCreate(
                    entries=[
                        ReportEntryInput(
                            project_id=project.id,
                            completed_work="Prepared the demo work for review.",
                            remaining_work="Continue the next implementation step.",
                            blocker_note=None,
                        )
                    ]
                ),
                current_user=employee,
            )
            report_count += 1

            entry_id = draft.revision.entries[0].id

            if employee.seniority == Seniority.junior:
                report_reviewers.assign_general_entry_reviewer(
                    db=db,
                    entry_id=entry_id,
                    data=ReportEntryReviewerAssign(
                        reviewer_id=senior.id
                    ),
                    current_manager=manager,
                )

            # Keep the last pair's reports as drafts.
            if index == 3:
                continue

            report_submission.submit_my_daily_report(
                db=db,
                revision_id=draft.revision.id,
                current_user=employee,
            )

            # Two reviewed junior reports; one awaits review.
            if (
                employee.seniority == Seniority.junior
                and index in (0, 1)
            ):
                report_reviews.review_report_entry(
                    db=db,
                    entry_id=entry_id,
                    data=ReportEntryReviewCreate(
                        decision=ReviewDecision.approved,
                        feedback="Demo report reviewed.",
                    ),
                    current_user=senior,
                )

    print("Creating future leave requests...")

    # Use next Monday so the requested dates are in the future.
    days_until_monday = (7 - today.weekday()) % 7 or 7
    leave_day = today + timedelta(days=days_until_monday)

    for index, employee in enumerate((pairs[2][1], pairs[3][1])):
        leave = leaves.create_leave_request(
            db=db,
            data=LeaveCreate(
                start_date=leave_day,
                end_date=leave_day,
                leave_type="full_day",
                reason="Demo personal leave request for frontend testing.",
            ),
            current_user=employee,
        )

        if index == 0:
            leaves.decide_leave_request(
                db=db,
                leave_id=leave.id,
                data=LeaveDecision(status="approved"),
                current_manager=manager,
            )

    print("Creating in-app welcome notifications...")

    for employee in employees:
        notification = Notification(
            recipient_id=employee.id,
            event_type="demo_welcome",
            message="Welcome to the demo workspace. Review your projects and tasks.",
            deduplication_key=f"frontend-demo-v1:welcome:{employee.id}",
            created_at=datetime.now(timezone.utc),
        )
        db.add(notification)
        db.flush()

        db.add(
            NotificationDelivery(
                notification_id=notification.id,
                channel=NotificationChannel.in_app,
                attempt_number=1,
                status=DeliveryStatus.sent,
                attempted_at=datetime.now(timezone.utc),
            )
        )

    # Do not seed across a reporting-date boundary.
    if datetime.now(office_timezone).date() != today:
        raise RuntimeError(
            "The office date changed during setup. Run the script again."
        )

    summary = {
        "database": EXPECTED_DATABASE,
        "manager_email": manager.email,
        "manager_created": manager_created,
        "employee_emails": employee_emails,
        "project_ids": [project.id for project in created_projects],
        "main_task_ids": [task.id for task in main_tasks],
        "subtask_ids": [task.id for task in child_tasks],
        "report_count": report_count,
        "reports_skipped_due_to_exemption": skipped_reports,
    }

    audit(
        db, manager, SEED_ACTION, "user", manager.id, summary
    )
    db.flush()
    db.commit()

    return summary


def main():
    if settings.db_name != EXPECTED_DATABASE:
        raise RuntimeError(
            f"Expected DB_NAME={EXPECTED_DATABASE}; "
            f"configured database is {settings.db_name!r}."
        )

    # Verify the real database and check for a completed seed.
    with engine.connect() as connection:
        actual = connection.scalar(
            text("SELECT current_database()")
        )

        if actual != EXPECTED_DATABASE:
            raise RuntimeError("Connected to the wrong database.")

        existing = connection.scalar(
            select(AuditEvent.change_summary)
            .where(AuditEvent.action == SEED_ACTION)
            .limit(1)
        )

    if existing is not None:
        print("This demo dataset was already created. No changes made.")
        print(json.dumps(existing, indent=2))
        return

    print(f"Target database: {EXPECTED_DATABASE}")
    print("Existing records and passwords will be preserved.")
    print("Choose a password for the NEW demo accounts.")
    print("The password will not appear while typing.")

    password = getpass("Demo account password: ")
    confirmation = getpass("Confirm demo password: ")

    if (
        not password.strip()
        or not 15 <= len(password) <= 128
        or password != confirmation
    ):
        raise RuntimeError(
            "Passwords must match and contain 15–128 characters, "
            "with at least one non-space character."
        )

    # The outer transaction owns the final commit.
    with engine.connect() as connection:
        with connection.begin():
            connection.execute(
                text("SET LOCAL lock_timeout = '10s'")
            )

            # Prevent simultaneous runs of this particular seed.
            locked = connection.scalar(
                text(
                    "SELECT pg_try_advisory_xact_lock("
                    "731921, 1)"
                )
            )

            if not locked:
                raise RuntimeError("Another demo seed is running.")

            with Session(
                bind=connection,
                join_transaction_mode="create_savepoint",
                expire_on_commit=False,
                autoflush=False,
            ) as db:
                # Recheck after acquiring the seed lock.
                existing = db.scalar(
                    select(AuditEvent.change_summary)
                    .where(AuditEvent.action == SEED_ACTION)
                    .limit(1)
                )

                if existing is not None:
                    print("Another run already completed. No changes made.")
                    return

                summary = populate(db, password)

        # Reaching here means the outer transaction committed.
        print("\nDemo data committed successfully.")
        print(json.dumps(summary, indent=2))
        print("\nNew demo accounts use the password you entered.")
        print("An existing manager keeps their existing password.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled. Any uncommitted demo records were rolled back.")
        raise SystemExit(1)
    except HTTPException as exc:
        print(f"\nDemo setup rejected: {exc.detail}")
        print("The new dataset was rolled back.")
        raise SystemExit(1)
    except SQLAlchemyError:
        print(
            "\nDatabase operation failed. The new dataset was rolled back. "
            "Check migrations, database access, and competing transactions."
        )
        raise SystemExit(1)
    except Exception as exc:
        print(f"\nSetup failed: {type(exc).__name__}: {exc}")
        print("Any uncommitted demo records were rolled back.")
        raise SystemExit(1)