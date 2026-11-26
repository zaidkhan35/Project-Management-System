"""Project membership operations and audit history."""

import logging
from datetime import datetime, timezone

from fastapi import HTTPException, Response
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.schemas.core.project_memberships import (
    ProjectMembershipCreate,
    ProjectMembershipOut,
)
from app.services.core.project_queries import (
    open_project_blockers_statement,
)
from model import (
    AuditEvent,
    Blocker,
    CoverageStatus,
    DailyReport,
    LeaveRequest,
    Project,
    ProjectMembership,
    ProjectStatus,
    ReportEntry,
    ReportEntryReview,
    ReportRevision,
    ReportType,
    Task,
    TaskAssignmentHistory,
    TaskCoverage,
    TaskStatus,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# SHARED CHECKS
# ============================================================

def _error(status_code: int, detail: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail=detail,
        headers={"Cache-Control": "no-store"},
    )


def _require_active_user(user: User) -> None:
    if not user.is_active:
        raise _error(403, "An active account is required")


def _require_manager_write(
    user: User,
    x_requested_with: str,
) -> None:
    _require_active_user(user)

    if user.role != UserRole.admin_manager:
        raise _error(
            403,
            "Only an Admin/Manager can perform this action",
        )

    if x_requested_with != "office-pms":
        raise _error(
            403,
            "Required request header is missing or invalid",
        )


def _validate_project_id(project_id: int) -> None:
    if project_id < 1:
        raise _error(422, "Project ID must be greater than zero")


# ============================================================
# PENDING DAILY-REPORT REVIEW RESPONSIBILITIES
#
# Called while the project is locked.
#
# Checks only the latest revision of each junior report.
# Includes drafts and submitted entries without a saved review.
# Includes entries attached to archived tasks.
#
# Office-general entries have no project and do not block
# leaving an unrelated project.
# ============================================================

def _pending_report_review_entry_id(
    db: Session,
    project_id: int,
    reviewer_id: int,
) -> int | None:
    entry_task = aliased(Task)
    parent_task = aliased(Task)
    newer_revision = aliased(ReportRevision)

    has_newer_revision = (
        select(newer_revision.id)
        .where(
            newer_revision.report_id == ReportRevision.report_id,
            newer_revision.version_number
            > ReportRevision.version_number,
        )
        .correlate(ReportRevision)
        .exists()
    )

    has_saved_review = (
        select(ReportEntryReview.id)
        .where(ReportEntryReview.entry_id == ReportEntry.id)
        .correlate(ReportEntry)
        .exists()
    )

    resolved_project_id = func.coalesce(
        ReportEntry.project_id,
        entry_task.project_id,
        parent_task.project_id,
    )

    return db.scalar(
        select(ReportEntry.id)
        .select_from(ReportEntry)
        .join(
            ReportRevision,
            ReportRevision.id == ReportEntry.revision_id,
        )
        .join(
            DailyReport,
            DailyReport.id == ReportRevision.report_id,
        )
        .outerjoin(
            entry_task,
            entry_task.id == ReportEntry.task_id,
        )
        .outerjoin(
            parent_task,
            parent_task.id == entry_task.parent_task_id,
        )
        .where(
            ReportEntry.reviewer_id == reviewer_id,
            DailyReport.report_type == ReportType.junior_update,
            resolved_project_id == project_id,
            ~has_newer_revision,
            ~has_saved_review,
        )
        .order_by(ReportEntry.id)
        .limit(1)
    )


# ============================================================
# ADD MEMBER
# Returning employees receive a new membership period.
# Earlier membership records remain unchanged.
# ============================================================

def add_project_member(
    *,
    project_id: int,
    data: ProjectMembershipCreate,
    response: Response,
    current_manager: User,
    db: Session,
    x_requested_with: str,
):
    _require_manager_write(current_manager, x_requested_with)
    _validate_project_id(project_id)

    try:
        project = db.scalar(
            select(Project)
            .where(Project.id == project_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if project is None:
            raise _error(404, "Project not found")

        if (
            project.archived_at is not None
            or project.status not in {
                ProjectStatus.planned,
                ProjectStatus.active,
            }
        ):
            raise _error(
                409,
                "Members can only be added to planned or active projects",
            )

        employee = db.scalar(
            select(User)
            .where(User.id == data.user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if employee is None:
            raise _error(404, "Employee not found")

        if employee.role != UserRole.employee:
            raise _error(
                409,
                "Only employee accounts can be added as project members",
            )

        if not employee.is_active:
            raise _error(
                409,
                "An inactive employee cannot be added to a project",
            )

        existing_membership_id = db.scalar(
            select(ProjectMembership.id)
            .where(
                ProjectMembership.project_id == project.id,
                ProjectMembership.user_id == employee.id,
                ProjectMembership.left_at.is_(None),
            )
        )

        if existing_membership_id is not None:
            raise _error(
                409,
                "Employee is already a member of this project",
            )

        membership = ProjectMembership(
            project_id=project.id,
            user_id=employee.id,
            assigned_by=current_manager.id,
            joined_at=datetime.now(timezone.utc),
            left_at=None,
        )

        db.add(membership)
        db.flush()

        db.add(
            AuditEvent(
                actor_id=current_manager.id,
                action="project_member_added",
                record_type="project_membership",
                record_id=membership.id,
                change_summary={
                    "project_id": project.id,
                    "user_id": employee.id,
                },
            )
        )

        result = ProjectMembershipOut.model_validate(membership)
        db.commit()

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError as exc:
        db.rollback()

        diagnostic = getattr(exc.orig, "diag", None)
        constraint_name = getattr(
            diagnostic,
            "constraint_name",
            None,
        )

        if constraint_name == "uq_active_membership":
            raise _error(
                409,
                "Employee is already a member of this project",
            ) from None

        logger.error(
            "Database constraint failed adding project member"
        )

        raise _error(
            503,
            "Project membership creation is temporarily unavailable",
        ) from None

    except SQLAlchemyError:
        db.rollback()
        logger.error(
            "Database operation failed adding project member"
        )

        raise _error(
            503,
            "Project membership creation is temporarily unavailable",
        ) from None

    response.headers["Cache-Control"] = "no-store"
    return result


# ============================================================
# LIST MEMBERS
# ============================================================

def list_project_members(
    *,
    project_id: int,
    response: Response,
    include_history: bool,
    limit: int,
    offset: int,
    current_user: User,
    db: Session,
):
    _require_active_user(current_user)
    _validate_project_id(project_id)

    if not 1 <= limit <= 100 or offset < 0:
        raise _error(
            422,
            "Limit must be 1 to 100 and offset cannot be negative",
        )

    try:
        existing_project_id = db.scalar(
            select(Project.id)
            .where(Project.id == project_id)
        )

        if existing_project_id is None:
            raise _error(404, "Project not found")

        statement = select(ProjectMembership).where(
            ProjectMembership.project_id == project_id
        )

        if not include_history:
            statement = statement.where(
                ProjectMembership.left_at.is_(None)
            )

        statement = (
            statement
            .order_by(
                ProjectMembership.joined_at.desc(),
                ProjectMembership.id.desc(),
            )
            .offset(offset)
            .limit(limit)
        )

        memberships = db.scalars(statement).all()

        result = [
            ProjectMembershipOut.model_validate(membership)
            for membership in memberships
        ]

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()
        logger.error(
            "Database operation failed listing project members"
        )

        raise _error(
            503,
            "Project membership listing is temporarily unavailable",
        ) from None

    response.headers["Cache-Control"] = "no-store"
    return result


# ============================================================
# REMOVE MEMBER
# Ends membership without deleting historical records.
# ============================================================

def remove_project_member(
    *,
    project_id: int,
    user_id: int,
    response: Response,
    current_manager: User,
    db: Session,
    x_requested_with: str,
):
    _require_manager_write(current_manager, x_requested_with)
    _validate_project_id(project_id)

    if user_id < 1:
        raise _error(422, "User ID must be greater than zero")

    try:
        # Related task, coverage, blocker, and report workflows
        # must acquire this same project lock before changing
        # responsibilities or checking current membership.
        project = db.scalar(
            select(Project)
            .where(Project.id == project_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if project is None:
            raise _error(404, "Project not found")

        if (
            project.status == ProjectStatus.archived
            or project.archived_at is not None
        ):
            raise _error(
                409,
                "Archived project memberships cannot be changed",
            )

        membership = db.scalar(
            select(ProjectMembership)
            .where(
                ProjectMembership.project_id == project_id,
                ProjectMembership.user_id == user_id,
                ProjectMembership.left_at.is_(None),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if membership is None:
            raise _error(
                404,
                "Current project membership not found",
            )

        main_task_ids = select(Task.id).where(
            Task.project_id == project_id,
            Task.parent_task_id.is_(None),
        )

        project_task_filter = or_(
            Task.project_id == project_id,
            Task.parent_task_id.in_(main_task_ids),
        )

        current_owner_id = (
            select(TaskAssignmentHistory.new_assignee)
            .where(TaskAssignmentHistory.task_id == Task.id)
            .order_by(
                TaskAssignmentHistory.sequence_number.desc()
            )
            .limit(1)
            .correlate(Task)
            .scalar_subquery()
        )

        blocking_task_id = db.scalar(
            select(Task.id)
            .where(
                project_task_filter,
                Task.archived_at.is_(None),
                Task.status != TaskStatus.done,
                or_(
                    current_owner_id == user_id,
                    Task.reviewer_id == user_id,
                ),
            )
            .limit(1)
        )

        if blocking_task_id is not None:
            raise _error(
                409,
                (
                    "Reassign or complete this employee's unfinished "
                    "tasks and task-review responsibilities before removal"
                ),
            )

        blocking_coverage_id = db.scalar(
            select(TaskCoverage.id)
            .join(Task, Task.id == TaskCoverage.task_id)
            .join(
                LeaveRequest,
                LeaveRequest.id == TaskCoverage.leave_request_id,
            )
            .where(
                project_task_filter,
                TaskCoverage.status.in_([
                    CoverageStatus.scheduled,
                    CoverageStatus.active,
                ]),
                or_(
                    TaskCoverage.replacement_id == user_id,
                    LeaveRequest.user_id == user_id,
                ),
            )
            .limit(1)
        )

        if blocking_coverage_id is not None:
            raise _error(
                409,
                (
                    "This employee is involved in scheduled or active "
                    "temporary coverage. Resolve that coverage before "
                    "removing the employee from the project"
                ),
            )

        blocking_blocker_id = db.scalar(
            open_project_blockers_statement(project.id)
            .where(Blocker.responsible_user_id == user_id)
            .limit(1)
        )

        if blocking_blocker_id is not None:
            raise _error(
                409,
                (
                    "Resolve or reassign this employee's open blockers "
                    "before removing them from the project"
                ),
            )

        # A completed or archived task can still have a daily
        # report entry awaiting review, so check this separately.
        pending_entry_id = _pending_report_review_entry_id(
            db=db,
            project_id=project_id,
            reviewer_id=user_id,
        )

        if pending_entry_id is not None:
            raise _error(
                409,
                (
                    "This employee is assigned to an unreviewed entry "
                    "in a junior report's latest revision. Resolve that "
                    "report-review responsibility before removing "
                    "the employee from the project"
                ),
            )

        left_at = datetime.now(timezone.utc)

        if left_at <= membership.joined_at:
            raise _error(
                409,
                "Membership start time has not passed. Please retry later.",
            )

        membership.left_at = left_at

        db.add(
            AuditEvent(
                actor_id=current_manager.id,
                action="project_member_removed",
                record_type="project_membership",
                record_id=membership.id,
                change_summary={
                    "project_id": project_id,
                    "user_id": user_id,
                    "left_at": left_at.isoformat(),
                },
            )
        )

        db.flush()
        result = ProjectMembershipOut.model_validate(membership)
        db.commit()

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()
        logger.error(
            "Database operation failed removing project member"
        )

        raise _error(
            503,
            "Project membership removal is temporarily unavailable",
        ) from None

    response.headers["Cache-Control"] = "no-store"
    return result