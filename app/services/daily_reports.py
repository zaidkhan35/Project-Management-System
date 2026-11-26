import logging
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from config import settings

from app.schemas.daily_reports import (
    DailyReportDraftCreate,
    DailyReportDraftOut,
    ReportEntryContentUpdate,
    ReportEntryOut,
    ReportRevisionOut,
)

from app.services.report_history import (
    get_report_checkpoint,
    get_task_owner_at,
    report_predates_archive,
    was_project_member_at,
)
from app.services.report_work_date import validate_report_work_date

from model import (
    AuditEvent,
    DailyReport,
    LeaveRequest,
    LeaveStatus,
    OfficeHoliday,
    Project,
    ProjectMembership,
    ProjectStatus,
    ReportEntry,
    ReportRequirement,
    ReportRevision,
    ReportType,
    RequirementState,
    Seniority,
    Task,
    TaskAssignmentHistory,
    User,
    UserRole,
    ReportEntryReview,
)


logger = logging.getLogger(__name__)


# ============================================================
# BUSINESS-RULE CONFLICT
# ============================================================

def _conflict(detail: str) -> None:
    raise HTTPException(
        status_code=409,
        detail=detail,
    )


# ============================================================
# LOAD AND LOCK ENTRY TARGETS
#
# Lock projects first, then main tasks, then subtasks.
# This follows the ordering used by coverage services.
#
# Returns:
# - Tasks indexed by ID.
# - Main tasks indexed by ID.
# - Referenced project IDs.
#
# Archived targets require a work date before their archive date.
# Omitting work_date preserves the default archived-target rejection.
# Does not commit. The calling service owns the transaction.
# ============================================================

def _lock_entry_targets(
    db: Session,
    data: DailyReportDraftCreate,
    *,
    work_date: date | None = None,
):
    task_ids = {
        entry.task_id
        for entry in data.entries
        if entry.task_id is not None
    }

    project_ids = {
        entry.project_id
        for entry in data.entries
        if entry.project_id is not None
    }

    initial_tasks = (
        db.scalars(
            select(Task).where(Task.id.in_(task_ids))
        ).all()
        if task_ids
        else []
    )

    if {task.id for task in initial_tasks} != task_ids:
        raise HTTPException(
            status_code=404,
            detail="One or more report tasks were not found",
        )

    # Save identifiers separately because ORM objects will
    # be refreshed after acquiring locks.
    initial_hierarchy = {
        task.id: (task.parent_task_id, task.project_id)
        for task in initial_tasks
    }

    main_ids = {
        task.parent_task_id or task.id
        for task in initial_tasks
    }

    initial_mains = (
        db.scalars(
            select(Task).where(Task.id.in_(main_ids))
        ).all()
        if main_ids
        else []
    )

    if (
        {task.id for task in initial_mains} != main_ids
        or any(
            task.parent_task_id is not None
            or task.project_id is None
            for task in initial_mains
        )
    ):
        _conflict("A report task has an invalid project hierarchy")

    initial_projects = {
        task.id: task.project_id
        for task in initial_mains
    }

    project_ids.update(initial_projects.values())

    # --------------------------------------------------------
    # LOCK PROJECTS
    # --------------------------------------------------------

    projects = (
        db.scalars(
            select(Project)
            .where(Project.id.in_(project_ids))
            .order_by(Project.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
        if project_ids
        else []
    )

    if {project.id for project in projects} != project_ids:
        raise HTTPException(
            status_code=404,
            detail="One or more report projects were not found",
        )

    for project in projects:
        is_archived = (
            project.status == ProjectStatus.archived
            or project.archived_at is not None
        )

        if is_archived and not report_predates_archive(
            work_date,
            project.archived_at,
        ):
            _conflict(
                "Reporting on an archived project requires "
                "a work date before its archive date"
            )

    # --------------------------------------------------------
    # LOCK MAIN TASKS
    # --------------------------------------------------------

    mains = (
        db.scalars(
            select(Task)
            .where(Task.id.in_(main_ids))
            .order_by(Task.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
        if main_ids
        else []
    )

    main_by_id = {
        task.id: task
        for task in mains
    }

    if (
        set(main_by_id) != main_ids
        or any(
            task.parent_task_id is not None
            or task.project_id != initial_projects[task.id]
            for task in mains
        )
    ):
        _conflict("Task hierarchy changed. Reload and retry.")

    # --------------------------------------------------------
    # LOCK SUBTASKS
    # --------------------------------------------------------

    child_ids = task_ids - main_ids

    children = (
        db.scalars(
            select(Task)
            .where(Task.id.in_(child_ids))
            .order_by(Task.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
        if child_ids
        else []
    )

    tasks = {
        task.id: task
        for task in mains + children
    }

    if any(
        task_id not in tasks
        or (
            tasks[task_id].parent_task_id,
            tasks[task_id].project_id,
        ) != initial_hierarchy[task_id]
        for task_id in task_ids
    ):
        _conflict("Task hierarchy changed. Reload and retry.")

    # Check both parent tasks and selected subtasks.
    for task in tasks.values():
        if (
            task.archived_at is not None
            and not report_predates_archive(
                work_date,
                task.archived_at,
            )
        ):
            _conflict(
                "Reporting on an archived task requires "
                "a work date before its archive date"
            )

    return tasks, main_by_id, project_ids


# ============================================================
# CREATE A DAILY REPORT DRAFT FOR TODAY OR AN ELIGIBLE PAST DATE
#
# Employee creates their own draft.
# Requirement must already exist.
#
# Creates together:
# - DailyReport.
# - First ReportRevision.
# - ReportEntry records.
# - AuditEvent.
#
# Empty drafts are allowed.
# Does not submit the report.
# Does not overwrite an existing report.
# ============================================================

def create_daily_report_draft(
    db: Session,
    requirement_id: int,
    data: DailyReportDraftCreate,
    current_user: User,
) -> DailyReportDraftOut:
    if (
        not current_user.is_active
        or current_user.role != UserRole.employee
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "Only active employees can create "
                "their own report drafts"
            ),
        )

    if requirement_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Requirement ID must be greater than zero",
        )

    try:
        # Check ownership before locking requested projects.
        owned_work_date = db.scalar(
            select(ReportRequirement.work_date).where(
                ReportRequirement.id == requirement_id,
                ReportRequirement.user_id == current_user.id,
            )
        )

        if owned_work_date is None:
            raise HTTPException(
                status_code=404,
                detail="Reporting requirement not found",
            )

        tasks, mains, project_ids = _lock_entry_targets(
            db=db,
            data=data,
            work_date=owned_work_date,
        )

        # ----------------------------------------------------
        # LOCK EMPLOYEE AND POTENTIAL REVIEWERS
        # ----------------------------------------------------

        reviewer_ids = {
            task.reviewer_id
            for task in tasks.values()
            if task.reviewer_id is not None
        }

        users = db.scalars(
            select(User)
            .where(
                User.id.in_(
                    reviewer_ids | {current_user.id}
                )
            )
            .order_by(User.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        users_by_id = {
            user.id: user
            for user in users
        }

        employee = users_by_id.get(current_user.id)

        if (
            employee is None
            or not employee.is_active
            or employee.role != UserRole.employee
        ):
            raise HTTPException(
                status_code=403,
                detail="Your employee account is unavailable",
            )

        if employee.seniority not in {
            Seniority.senior,
            Seniority.junior,
        }:
            _conflict(
                "Employee seniority must be configured before reporting"
            )

        # ----------------------------------------------------
        # LOCK AND CHECK REQUIREMENT
        # ----------------------------------------------------

        requirement = db.scalar(
            select(ReportRequirement)
            .where(
                ReportRequirement.id == requirement_id,
                ReportRequirement.user_id == employee.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if requirement is None:
            raise HTTPException(
                status_code=404,
                detail="Reporting requirement not found",
            )

        now = datetime.now(timezone.utc)

        validate_report_work_date(
            db=db,
            requirement=requirement,
            employee_id=employee.id,
            now=now,
        )

        checkpoint = get_report_checkpoint(
            requirement.work_date,
            now=now,
        )

        existing_id = db.scalar(
            select(DailyReport.id).where(
                DailyReport.requirement_id == requirement.id
            )
        )

        if existing_id is not None:
            _conflict(
                "A report already exists for this date. "
                "Open its existing draft or revision."
            )

        # ----------------------------------------------------
        # PROJECT MEMBERSHIP
        # ----------------------------------------------------

        memberships = (
            set(
                db.execute(
                    select(
                        ProjectMembership.project_id,
                        ProjectMembership.user_id,
                    )
                    .where(
                        ProjectMembership.project_id.in_(project_ids),
                        ProjectMembership.user_id.in_(
                            set(users_by_id)
                        ),
                        ProjectMembership.left_at.is_(None),
                    )
                ).all()
            )
            if project_ids
            else set()
        )

        # Author membership is checked historically. The memberships
        # set above remains the CURRENT membership check for reviewers.
        for project_id in sorted(project_ids):
            if not was_project_member_at(
                db=db,
                project_id=project_id,
                user_id=employee.id,
                checkpoint=checkpoint,
            ):
                raise HTTPException(
                    status_code=403,
                    detail=(
                        "You were not a member of this project "
                        "at the reporting checkpoint for this work date"
                    ),
                )

        # ----------------------------------------------------
        # VALIDATE ENTRIES AND DETERMINE REVIEWERS
        # ----------------------------------------------------

        entry_values = []

        for entry in data.entries:
            reviewer_id = None

            if entry.task_id is not None:
                task = tasks[entry.task_id]

                owner_id = get_task_owner_at(
                    db=db,
                    task_id=task.id,
                    checkpoint=checkpoint,
                )

                if owner_id != employee.id:
                    raise HTTPException(
                        status_code=403,
                        detail=(
                            "This task was not assigned to you "
                            "at the reporting checkpoint for this work date"
                        ),
                    )

                if employee.seniority == Seniority.junior:
                    if task.parent_task_id is None:
                        _conflict(
                            "Junior task entries must reference "
                            "assigned subtasks"
                        )

                    reviewer = users_by_id.get(task.reviewer_id)
                    project_id = mains[task.parent_task_id].project_id

                    if (
                        reviewer is None
                        or not reviewer.is_active
                        or reviewer.role != UserRole.employee
                        or reviewer.seniority != Seniority.senior
                        or employee.specialty_id is None
                        or reviewer.specialty_id != employee.specialty_id
                        or (project_id, reviewer.id) not in memberships
                    ):
                        _conflict(
                            "The subtask needs an eligible "
                            "active senior reviewer"
                        )

                    reviewer_id = reviewer.id

                elif task.parent_task_id is not None:
                    _conflict(
                        "Senior task entries must reference "
                        "assigned main tasks"
                    )

            # For general junior entries, reviewer_id stays NULL.
            # The manager assigns a reviewer before submission.
            entry_values.append(
                {
                    "task_id": entry.task_id,
                    "project_id": entry.project_id,
                    "completed_work": entry.completed_work,
                    "remaining_work": entry.remaining_work,
                    "blocker_note": entry.blocker_note,
                    "reviewer_id": reviewer_id,
                }
            )

        # ----------------------------------------------------
        # CREATE REPORT AND FIRST REVISION
        # ----------------------------------------------------

        report = DailyReport(
            requirement_id=requirement.id,
            report_type=(
                ReportType.junior_update
                if employee.seniority == Seniority.junior
                else ReportType.senior_report
            ),
        )

        db.add(report)
        db.flush()

        revision = ReportRevision(
            report_id=report.id,
            version_number=1,
            created_at=now,
            submitted_at=None,
        )

        db.add(revision)
        db.flush()

        entries = [
            ReportEntry(
                revision_id=revision.id,
                **values,
            )
            for values in entry_values
        ]

        db.add_all(entries)
        db.flush()

        # ----------------------------------------------------
        # AUDIT
        # Report text is not copied into the audit event.
        # ----------------------------------------------------

        db.add(
            AuditEvent(
                actor_id=employee.id,
                action="daily_report_draft_created",
                record_type="daily_report",
                record_id=report.id,
                change_summary={
                    "requirement_id": requirement.id,
                    "revision_id": revision.id,
                    "work_date": requirement.work_date.isoformat(),
                    "ownership_checkpoint": checkpoint.isoformat(),
                    "entry_count": len(entries),
                    "unassigned_junior_entries": (
                        sum(
                            entry.reviewer_id is None
                            for entry in entries
                        )
                        if employee.seniority == Seniority.junior
                        else 0
                    ),
                },
            )
        )

        # Build the response before committing.
        result = DailyReportDraftOut(
            id=report.id,
            requirement_id=requirement.id,
            report_type=report.report_type,
            revision=ReportRevisionOut(
                id=revision.id,
                report_id=report.id,
                version_number=1,
                created_at=revision.created_at,
                submitted_at=None,
                entries=[
                    ReportEntryOut.model_validate(entry)
                    for entry in entries
                ],
            ),
        )

        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed creating daily report draft"
        )

        raise HTTPException(
            status_code=503,
            detail="Report draft creation is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None



# ============================================================
# GET THE EMPLOYEE'S LATEST REPORT REVISION
#
# Uses the requirement ID to locate the report.
# Only the employee who owns the requirement can access it.
#
# Read-only: does not create, update, or submit anything.
# ============================================================

def get_my_daily_report(
    db: Session,
    requirement_id: int,
    current_user: User,
) -> DailyReportDraftOut:
    if (
        not current_user.is_active
        or current_user.role != UserRole.employee
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active employees can access their own reports here",
        )

    if requirement_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Requirement ID must be greater than zero",
        )

    try:
        # Filter by ownership inside the query.
        # Someone else's requirement also returns 404.
        report = db.scalar(
            select(DailyReport)
            .join(
                ReportRequirement,
                ReportRequirement.id == DailyReport.requirement_id,
            )
            .where(
                ReportRequirement.id == requirement_id,
                ReportRequirement.user_id == current_user.id,
            )
        )

        if report is None:
            raise HTTPException(
                status_code=404,
                detail="Report not found",
                headers={"Cache-Control": "no-store"},
            )

        revision = db.scalar(
            select(ReportRevision)
            .where(ReportRevision.report_id == report.id)
            .order_by(ReportRevision.version_number.desc())
            .limit(1)
        )

        if revision is None:
            raise HTTPException(
                status_code=409,
                detail="The report has no revision. Contact the manager.",
                headers={"Cache-Control": "no-store"},
            )

        entries = db.scalars(
            select(ReportEntry)
            .where(ReportEntry.revision_id == revision.id)
            .order_by(ReportEntry.id)
        ).all()

        return DailyReportDraftOut(
            id=report.id,
            requirement_id=report.requirement_id,
            report_type=report.report_type,
            revision=ReportRevisionOut(
                id=revision.id,
                report_id=report.id,
                version_number=revision.version_number,
                created_at=revision.created_at,
                submitted_at=revision.submitted_at,
                entries=[
                    ReportEntryOut.model_validate(entry)
                    for entry in entries
                ],
            ),
        )

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed retrieving daily report"
        )

        raise HTTPException(
            status_code=503,
            detail="Daily report is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None
    


# ============================================================
# UPDATE MY DRAFT ENTRY'S TEXT
#
# Only the author can edit.
# Only the latest, unsubmitted revision can be edited.
# Entries with review decisions cannot be changed in place.
#
# Lock order:
# employee -> requirement -> report -> revision -> entry
# ============================================================

def update_my_draft_entry(
    db: Session,
    entry_id: int,
    data: ReportEntryContentUpdate,
    current_user: User,
) -> ReportEntryOut:
    if (
        not current_user.is_active
        or current_user.role != UserRole.employee
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "Only active employees can edit "
                "their own report drafts"
            ),
        )

    if entry_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Entry ID must be greater than zero",
        )

    try:
        # Check ownership without exposing another employee's entry.
        info = db.execute(
            select(
                ReportRequirement.id.label("requirement_id"),
                DailyReport.id.label("report_id"),
                ReportRevision.id.label("revision_id"),
            )
            .select_from(ReportEntry)
            .join(
                ReportRevision,
                ReportRevision.id == ReportEntry.revision_id,
            )
            .join(
                DailyReport,
                DailyReport.id == ReportRevision.report_id,
            )
            .join(
                ReportRequirement,
                ReportRequirement.id == DailyReport.requirement_id,
            )
            .where(
                ReportEntry.id == entry_id,
                ReportRequirement.user_id == current_user.id,
            )
        ).first()

        if info is None:
            raise HTTPException(
                status_code=404,
                detail="Report entry not found",
            )

        employee = db.scalar(
            select(User)
            .where(User.id == current_user.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if (
            employee is None
            or not employee.is_active
            or employee.role != UserRole.employee
        ):
            raise HTTPException(
                status_code=403,
                detail="Your employee account is unavailable",
            )

        requirement = db.scalar(
            select(ReportRequirement)
            .where(
                ReportRequirement.id == info.requirement_id,
                ReportRequirement.user_id == employee.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if requirement is None:
            raise HTTPException(
                status_code=404,
                detail="Reporting requirement not found",
            )

        report = db.scalar(
            select(DailyReport)
            .where(
                DailyReport.id == info.report_id,
                DailyReport.requirement_id == requirement.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if report is None:
            raise HTTPException(
                status_code=404,
                detail="Report not found",
            )

        revision = db.scalar(
            select(ReportRevision)
            .where(ReportRevision.report_id == report.id)
            .order_by(ReportRevision.version_number.desc())
            .limit(1)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if revision is None or revision.id != info.revision_id:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Only entries in the latest report revision "
                    "can be edited. Reload the report."
                ),
            )

        if revision.submitted_at is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Submitted revisions cannot be edited. "
                    "A new authorized revision is required."
                ),
            )

        entry = db.scalar(
            select(ReportEntry)
            .where(
                ReportEntry.id == entry_id,
                ReportEntry.revision_id == revision.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if entry is None:
            raise HTTPException(
                status_code=404,
                detail="Report entry not found",
            )

        review_id = db.scalar(
            select(ReportEntryReview.id)
            .where(ReportEntryReview.entry_id == entry.id)
            .limit(1)
        )

        if review_id is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "An entry with a review decision "
                    "cannot be edited in place"
                ),
            )

        # Only these text fields can change.
        fields = (
            "completed_work",
            "remaining_work",
            "blocker_note",
        )

        changed_fields = [
            name
            for name in fields
            if getattr(entry, name) != getattr(data, name)
        ]

        for name in changed_fields:
            setattr(entry, name, getattr(data, name))

        if changed_fields:
            db.add(
                AuditEvent(
                    actor_id=employee.id,
                    action="report_draft_entry_updated",
                    record_type="report_entry",
                    record_id=entry.id,
                    change_summary={
                        "report_id": report.id,
                        "revision_id": revision.id,
                        "version_number": revision.version_number,
                        "changed_fields": changed_fields,
                    },
                )
            )

            db.flush()

        result = ReportEntryOut.model_validate(entry)

        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed editing report draft entry"
        )

        raise HTTPException(
            status_code=503,
            detail="Report draft editing is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None
    




