"""Project operations, permissions, and audit history."""

import logging
from datetime import datetime, timezone

from fastapi import HTTPException, Response
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.core.projects import (
    ProjectCreate,
    ProjectOut,
    ProjectStatusUpdate,
    ProjectUpdate,
)
from app.services.core.project_queries import (
    open_project_blockers_statement,
)
from model import (
    AuditEvent,
    Project,
    ProjectStatus,
    Task,
    TaskStatus,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# SHARED CHECKS
# Authentication still happens through the router dependency.
# These checks also protect direct service calls.
# ============================================================

def _require_active_user(user: User) -> None:
    if not user.is_active:
        raise HTTPException(
            status_code=403,
            detail="An active account is required",
            headers={"Cache-Control": "no-store"},
        )


def _require_manager_write(
    user: User,
    x_requested_with: str,
) -> None:
    _require_active_user(user)

    if user.role != UserRole.admin_manager:
        raise HTTPException(
            status_code=403,
            detail="Only an Admin/Manager can perform this action",
            headers={"Cache-Control": "no-store"},
        )

    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
            headers={"Cache-Control": "no-store"},
        )


def _validate_project_id(project_id: int) -> None:
    if project_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Project ID must be greater than zero",
            headers={"Cache-Control": "no-store"},
        )


# ============================================================
# CREATE PROJECT
# ============================================================

def create_project(
    *,
    data: ProjectCreate,
    response: Response,
    current_manager: User,
    db: Session,
    x_requested_with: str,
):
    _require_manager_write(current_manager, x_requested_with)

    try:
        project = Project(
            name=data.name,
            description=data.description,
            start_date=data.start_date,
            target_end_date=data.target_end_date,
            status=ProjectStatus.planned,
            created_by=current_manager.id,
            archived_at=None,
        )

        db.add(project)

        # Obtain the project ID and database-generated defaults.
        db.flush()

        db.add(
            AuditEvent(
                actor_id=current_manager.id,
                action="project_created",
                record_type="project",
                record_id=project.id,
                change_summary={
                    "name": project.name,
                    "status": project.status.value,
                },
            )
        )

        result = ProjectOut.model_validate(project)
        db.commit()

    except SQLAlchemyError:
        db.rollback()
        logger.error("Database operation failed creating project")

        raise HTTPException(
            status_code=503,
            detail="Project creation is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"
    return result


# ============================================================
# LIST PROJECTS
# Active employees can view shared project information.
# ============================================================

def list_projects(
    *,
    response: Response,
    project_status: ProjectStatus | None,
    include_archived: bool,
    limit: int,
    offset: int,
    current_user: User,
    db: Session,
):
    _require_active_user(current_user)

    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="Limit must be 1 to 100 and offset cannot be negative",
            headers={"Cache-Control": "no-store"},
        )

    try:
        statement = select(Project)

        if project_status is not None:
            # An explicit status filter takes precedence.
            statement = statement.where(
                Project.status == project_status
            )

        elif not include_archived:
            statement = statement.where(
                Project.status != ProjectStatus.archived,
                Project.archived_at.is_(None),
            )

        statement = (
            statement
            .order_by(
                Project.created_at.desc(),
                Project.id.desc(),
            )
            .offset(offset)
            .limit(limit)
        )

        projects = db.scalars(statement).all()

        result = [
            ProjectOut.model_validate(project)
            for project in projects
        ]

    except SQLAlchemyError:
        db.rollback()
        logger.error("Database operation failed listing projects")

        raise HTTPException(
            status_code=503,
            detail="Project listing is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"
    return result


# ============================================================
# GET PROJECT
# ============================================================

def get_project(
    *,
    project_id: int,
    response: Response,
    current_user: User,
    db: Session,
):
    _require_active_user(current_user)
    _validate_project_id(project_id)

    try:
        project = db.scalar(
            select(Project).where(Project.id == project_id)
        )

        if project is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found",
                headers={"Cache-Control": "no-store"},
            )

        result = ProjectOut.model_validate(project)

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()
        logger.error("Database operation failed retrieving project")

        raise HTTPException(
            status_code=503,
            detail="Project details are temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"
    return result


# ============================================================
# UPDATE PROJECT DETAILS
# ============================================================

def update_project(
    *,
    project_id: int,
    data: ProjectUpdate,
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
            raise HTTPException(
                status_code=404,
                detail="Project not found",
                headers={"Cache-Control": "no-store"},
            )

        if (
            project.status == ProjectStatus.archived
            or project.archived_at is not None
        ):
            raise HTTPException(
                status_code=409,
                detail="Archived projects cannot be edited",
                headers={"Cache-Control": "no-store"},
            )

        before = {
            "name": project.name,
            "description": project.description,
            "start_date": project.start_date.isoformat(),
            "target_end_date": project.target_end_date.isoformat(),
        }

        after = {
            "name": data.name,
            "description": data.description,
            "start_date": data.start_date.isoformat(),
            "target_end_date": data.target_end_date.isoformat(),
        }

        # Identical requests create no additional audit event.
        if before != after:
            project.name = data.name
            project.description = data.description
            project.start_date = data.start_date
            project.target_end_date = data.target_end_date

            db.add(
                AuditEvent(
                    actor_id=current_manager.id,
                    action="project_updated",
                    record_type="project",
                    record_id=project.id,
                    change_summary={
                        "before": before,
                        "after": after,
                    },
                )
            )

        db.flush()
        result = ProjectOut.model_validate(project)
        db.commit()

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()
        logger.error("Database operation failed updating project")

        raise HTTPException(
            status_code=503,
            detail="Project update is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"
    return result


# ============================================================
# CHANGE PROJECT STATUS
# ============================================================

def change_project_status(
    *,
    project_id: int,
    data: ProjectStatusUpdate,
    response: Response,
    current_manager: User,
    db: Session,
    x_requested_with: str,
):
    _require_manager_write(current_manager, x_requested_with)
    _validate_project_id(project_id)

    allowed_transitions = {
        ProjectStatus.planned: {
            ProjectStatus.active,
            ProjectStatus.archived,
        },
        ProjectStatus.active: {
            ProjectStatus.completed,
            ProjectStatus.archived,
        },
        ProjectStatus.completed: {
            ProjectStatus.active,
            ProjectStatus.archived,
        },
        ProjectStatus.archived: set(),
    }

    try:
        project = db.scalar(
            select(Project)
            .where(Project.id == project_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if project is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found",
                headers={"Cache-Control": "no-store"},
            )

        previous_status = project.status
        requested_status = data.status

        if requested_status != previous_status:
            if requested_status not in allowed_transitions[previous_status]:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Cannot change project from "
                        f"{previous_status.value} to "
                        f"{requested_status.value}"
                    ),
                    headers={"Cache-Control": "no-store"},
                )

            if requested_status in {
                ProjectStatus.completed,
                ProjectStatus.archived,
            }:
                # Non-archived main tasks still in project scope.
                main_task_ids = select(Task.id).where(
                    Task.project_id == project.id,
                    Task.parent_task_id.is_(None),
                    Task.archived_at.is_(None),
                )

                if requested_status == ProjectStatus.completed:
                    first_main_task_id = db.scalar(
                        main_task_ids.limit(1)
                    )

                    if first_main_task_id is None:
                        raise HTTPException(
                            status_code=409,
                            detail="A project without tasks cannot be completed",
                            headers={"Cache-Control": "no-store"},
                        )

                # Check main tasks and their one-level subtasks.
                unfinished_task_id = db.scalar(
                    select(Task.id)
                    .where(
                        Task.archived_at.is_(None),
                        Task.status != TaskStatus.done,
                        or_(
                            Task.project_id == project.id,
                            Task.parent_task_id.in_(main_task_ids),
                        ),
                    )
                    .limit(1)
                )

                if unfinished_task_id is not None:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "Complete or explicitly remove unfinished "
                            "work from scope before completing or "
                            "archiving the project"
                        ),
                        headers={"Cache-Control": "no-store"},
                    )

            # Other workflows that change project blockers
            # must acquire the same project lock first.
            if requested_status == ProjectStatus.archived:
                open_blocker_id = db.scalar(
                    open_project_blockers_statement(
                        project.id
                    ).limit(1)
                )

                if open_blocker_id is not None:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "Resolve all project and task blockers "
                            "before archiving this project"
                        ),
                        headers={"Cache-Control": "no-store"},
                    )

            project.status = requested_status

            project.archived_at = (
                datetime.now(timezone.utc)
                if requested_status == ProjectStatus.archived
                else None
            )

            db.add(
                AuditEvent(
                    actor_id=current_manager.id,
                    action="project_status_changed",
                    record_type="project",
                    record_id=project.id,
                    change_summary={
                        "before": previous_status.value,
                        "after": requested_status.value,
                    },
                )
            )

        db.flush()
        result = ProjectOut.model_validate(project)
        db.commit()

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed changing project status"
        )

        raise HTTPException(
            status_code=503,
            detail="Project status update is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"
    return result