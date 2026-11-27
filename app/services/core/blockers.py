"""Blockers operations extracted from main.py.

Route inputs are supplied explicitly; existing transactions and HTTP behavior
are preserved, including cookies, response headers and permission checks.
"""

from datetime import datetime, timezone
from fastapi import HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from model import AuditEvent, ProjectStatus, User, UserRole, Task, TaskStatus, ProjectMembership, TaskAssignmentHistory, Seniority, Blocker, BlockerStatus
from app.schemas.core.blockers import BlockerCreate
from app.schemas.core.blockers import BlockerOut
from app.schemas.core.blockers import BlockerResolve
from app.schemas.core.blockers import BlockerReassign
from app.services.core.discussion_access import get_project_for_comments
from app.services.core.discussion_access import get_task_for_comments
from app.services.blocker_notifications import emit_blocker_notifications
import logging

logger = logging.getLogger(__name__)


def create_task_blocker(*, task_id: int, data: BlockerCreate, response: Response, current_user: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    try:
        # Checks project access and blocks archived targets.
        task = get_task_for_comments(
            task_id=task_id,
            current_user=current_user,
            db=db,
            for_write=True,
        )

        if task.status == TaskStatus.done:
            raise HTTPException(
                status_code=409,
                detail="Completed tasks cannot receive new blockers",
            )

        if task.parent_task_id is None:
            project_id = task.project_id
        else:
            project_id = db.scalar(
                select(Task.project_id)
                .where(
                    Task.id == task.parent_task_id,
                    Task.parent_task_id.is_(None),
                )
            )

        owner_id = db.scalar(
            select(TaskAssignmentHistory.new_assignee)
            .where(TaskAssignmentHistory.task_id == task.id)
            .order_by(
                TaskAssignmentHistory.sequence_number.desc()
            )
            .limit(1)
        )

        if owner_id is None:
            raise HTTPException(
                status_code=503,
                detail="Task assignment history is incomplete",
            )

        is_manager = current_user.role == UserRole.admin_manager

        if not is_manager and owner_id != current_user.id:
            raise HTTPException(
                status_code=403,
                detail="Only the current task owner or a manager can report a blocker",
            )

        if is_manager:
            if data.responsible_user_id is None:
                raise HTTPException(
                    status_code=422,
                    detail="A manager must choose the responsible senior",
                )

            responsible_id = data.responsible_user_id

        elif current_user.seniority == Seniority.junior:
            if task.parent_task_id is None or task.reviewer_id is None:
                raise HTTPException(
                    status_code=409,
                    detail="A junior's task must have an assigned senior reviewer",
                )

            responsible_id = task.reviewer_id

            if (
                data.responsible_user_id is not None
                and data.responsible_user_id != responsible_id
            ):
                raise HTTPException(
                    status_code=403,
                    detail="Junior blockers must go to the assigned senior reviewer",
                )

        elif current_user.seniority == Seniority.senior:
            responsible_id = (
                data.responsible_user_id or current_user.id
            )

        else:
            raise HTTPException(
                status_code=403,
                detail="Your account cannot report this task blocker",
            )

        responsible_user = db.scalar(
            select(User)
            .where(User.id == responsible_id)
            .with_for_update()
        )

        if responsible_user is None:
            raise HTTPException(
                status_code=404,
                detail="Responsible employee not found",
            )

        if (
            not responsible_user.is_active
            or responsible_user.role != UserRole.employee
            or responsible_user.seniority != Seniority.senior
        ):
            raise HTTPException(
                status_code=409,
                detail="The responsible person must be an active senior employee",
            )

        # Senior-to-peer escalation follows the specialty rule.
        if (
            not is_manager
            and current_user.seniority == Seniority.senior
            and responsible_user.specialty_id != current_user.specialty_id
        ):
            raise HTTPException(
                status_code=409,
                detail="Choose a senior colleague with the same specialty",
            )

        membership_id = db.scalar(
            select(ProjectMembership.id)
            .where(
                ProjectMembership.project_id == project_id,
                ProjectMembership.user_id == responsible_user.id,
                ProjectMembership.left_at.is_(None),
            )
        )

        if membership_id is None:
            raise HTTPException(
                status_code=409,
                detail="The responsible senior must be a current project member",
            )

        blocker = Blocker(
            project_id=None,
            task_id=task.id,
            reported_by=current_user.id,
            responsible_user_id=responsible_user.id,
            description=data.description,
            status=BlockerStatus.open,
            resolved_at=None,
            resolution_note=None,
        )

        db.add(blocker)
        db.flush()

        db.add(
            AuditEvent(
                actor_id=current_user.id,
                action="task_blocker_created",
                record_type="blocker",
                record_id=blocker.id,
                change_summary={
                    "task_id": task.id,
                    "responsible_user_id": responsible_user.id,
                },
            )
        )

        result = BlockerOut.model_validate(blocker)

        emit_blocker_notifications(db, blocker, current_user, "blocker_created", project_id)
        db.commit()

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed creating task blocker")

        raise HTTPException(
            status_code=503,
            detail="Blocker creation is temporarily unavailable",
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def list_task_blockers(*, task_id: int, response: Response, blocker_status: BlockerStatus | None, limit: int, offset: int, current_user: User, db: Session):
    try:
        task = get_task_for_comments(
            task_id=task_id,
            current_user=current_user,
            db=db,
        )

        statement = select(Blocker).where(
            Blocker.task_id == task.id,
            Blocker.project_id.is_(None),
        )

        if blocker_status is not None:
            statement = statement.where(
                Blocker.status == blocker_status
            )

        statement = (
            statement
            .order_by(Blocker.created_at.desc(), Blocker.id.desc())
            .offset(offset)
            .limit(limit)
        )

        blockers = db.scalars(statement).all()

        result = [
            BlockerOut.model_validate(blocker)
            for blocker in blockers
        ]

    except SQLAlchemyError:
        logger.error("Database operation failed listing task blockers")

        raise HTTPException(
            status_code=503,
            detail="Blocker listing is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def get_blocker_for_change(
    blocker_id: int,
    current_user: User,
    db: Session,
) -> tuple[Blocker, int]:
    if blocker_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Blocker ID must be greater than zero",
        )

    blocker_info = db.execute(
        select(Blocker.project_id, Blocker.task_id)
        .where(Blocker.id == blocker_id)
    ).first()

    if blocker_info is None:
        raise HTTPException(
            status_code=404,
            detail="Blocker not found",
        )

    if blocker_info.project_id is not None:
        project = get_project_for_comments(
            project_id=blocker_info.project_id,
            current_user=current_user,
            db=db,
            for_write=True,
        )

        project_id = project.id

    elif blocker_info.task_id is not None:
        task = get_task_for_comments(
            task_id=blocker_info.task_id,
            current_user=current_user,
            db=db,
            for_write=True,
            # An existing blocker must remain resolvable after
            # its task leaves scope. Archived projects still
            # remain read-only, and normal permissions apply.
            allow_archived_task=True,
        )

        if task.parent_task_id is None:
            project_id = task.project_id
        else:
            project_id = db.scalar(
                select(Task.project_id)
                .where(
                    Task.id == task.parent_task_id,
                    Task.parent_task_id.is_(None),
                )
            )

    else:
        raise HTTPException(
            status_code=409,
            detail="Blocker target is invalid",
        )

    if project_id is None:
        raise HTTPException(
            status_code=409,
            detail="Blocker project could not be determined",
        )

    blocker = db.scalar(
        select(Blocker)
        .where(Blocker.id == blocker_id)
        .with_for_update()
    )

    if blocker is None:
        raise HTTPException(
            status_code=404,
            detail="Blocker not found",
        )

    return blocker, project_id


def resolve_blocker(*, blocker_id: int, data: BlockerResolve, response: Response, current_user: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    try:
        blocker, project_id = get_blocker_for_change(
            blocker_id=blocker_id,
            current_user=current_user,
            db=db,
        )

        is_manager = current_user.role == UserRole.admin_manager

        is_responsible_senior = (
            blocker.responsible_user_id == current_user.id
            and current_user.role == UserRole.employee
            and current_user.seniority == Seniority.senior
        )

        if not is_manager and not is_responsible_senior:
            raise HTTPException(
                status_code=403,
                detail="Only the responsible senior or a manager can resolve this blocker",
            )

        if blocker.status == BlockerStatus.resolved:
            raise HTTPException(
                status_code=409,
                detail="This blocker is already resolved",
            )

        blocker.status = BlockerStatus.resolved
        blocker.resolved_at = datetime.now(timezone.utc)
        blocker.resolution_note = data.resolution_note

        db.add(
            AuditEvent(
                actor_id=current_user.id,
                action="blocker_resolved",
                record_type="blocker",
                record_id=blocker.id,
                change_summary={
                    "project_id": project_id,
                    "task_id": blocker.task_id,
                    "responsible_user_id": blocker.responsible_user_id,
                },
            )
        )

        db.flush()

        result = BlockerOut.model_validate(blocker)

        emit_blocker_notifications(db, blocker, current_user, "blocker_resolved", project_id)
        db.commit()

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed resolving blocker")

        raise HTTPException(
            status_code=503,
            detail="Blocker resolution is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def reassign_blocker(*, blocker_id: int, data: BlockerReassign, response: Response, current_manager: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    try:
        blocker, project_id = get_blocker_for_change(
            blocker_id=blocker_id,
            current_user=current_manager,
            db=db,
        )

        if blocker.status != BlockerStatus.open:
            raise HTTPException(
                status_code=409,
                detail="Resolved blockers cannot be reassigned",
            )

        replacement = db.scalar(
            select(User)
            .where(User.id == data.responsible_user_id)
            .with_for_update()
        )

        if replacement is None:
            raise HTTPException(
                status_code=404,
                detail="Replacement senior not found",
            )

        if (
            not replacement.is_active
            or replacement.role != UserRole.employee
            or replacement.seniority != Seniority.senior
        ):
            raise HTTPException(
                status_code=409,
                detail="Replacement must be an active senior employee",
            )

        membership_id = db.scalar(
            select(ProjectMembership.id)
            .where(
                ProjectMembership.project_id == project_id,
                ProjectMembership.user_id == replacement.id,
                ProjectMembership.left_at.is_(None),
            )
        )

        if membership_id is None:
            raise HTTPException(
                status_code=409,
                detail="Add the replacement senior to this project first",
            )

        previous_responsible_id = blocker.responsible_user_id

        if previous_responsible_id != replacement.id:
            blocker.responsible_user_id = replacement.id

            db.add(
                AuditEvent(
                    actor_id=current_manager.id,
                    action="blocker_reassigned",
                    record_type="blocker",
                    record_id=blocker.id,
                    change_summary={
                        "project_id": project_id,
                        "task_id": blocker.task_id,
                        "previous_responsible_user_id": previous_responsible_id,
                        "new_responsible_user_id": replacement.id,
                        "reason": data.reason,
                    },
                )
            )

        db.flush()

        result = BlockerOut.model_validate(blocker)

        db.commit()

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed reassigning blocker")

        raise HTTPException(
            status_code=503,
            detail="Blocker reassignment is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def create_project_blocker(*, project_id: int, data: BlockerCreate, response: Response, current_manager: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    if data.responsible_user_id is None:
        raise HTTPException(
            status_code=422,
            detail="Choose the senior responsible for this project blocker",
        )

    try:
        project = get_project_for_comments(
            project_id=project_id,
            current_user=current_manager,
            db=db,
            for_write=True,
        )

        if project.status not in {
            ProjectStatus.planned,
            ProjectStatus.active,
        }:
            raise HTTPException(
                status_code=409,
                detail="New blockers require a planned or active project",
            )

        responsible_user = db.scalar(
            select(User)
            .where(User.id == data.responsible_user_id)
            .with_for_update()
        )

        if responsible_user is None:
            raise HTTPException(
                status_code=404,
                detail="Responsible senior not found",
            )

        if (
            not responsible_user.is_active
            or responsible_user.role != UserRole.employee
            or responsible_user.seniority != Seniority.senior
        ):
            raise HTTPException(
                status_code=409,
                detail="The responsible person must be an active senior employee",
            )

        membership_id = db.scalar(
            select(ProjectMembership.id)
            .where(
                ProjectMembership.project_id == project.id,
                ProjectMembership.user_id == responsible_user.id,
                ProjectMembership.left_at.is_(None),
            )
        )

        if membership_id is None:
            raise HTTPException(
                status_code=409,
                detail="Add the responsible senior to this project first",
            )

        blocker = Blocker(
            project_id=project.id,
            task_id=None,
            reported_by=current_manager.id,
            responsible_user_id=responsible_user.id,
            description=data.description,
            status=BlockerStatus.open,
            resolved_at=None,
            resolution_note=None,
        )

        db.add(blocker)
        db.flush()

        db.add(
            AuditEvent(
                actor_id=current_manager.id,
                action="project_blocker_created",
                record_type="blocker",
                record_id=blocker.id,
                change_summary={
                    "project_id": project.id,
                    "responsible_user_id": responsible_user.id,
                },
            )
        )

        result = BlockerOut.model_validate(blocker)

        emit_blocker_notifications(db, blocker, current_manager, "blocker_created", project_id)
        db.commit()

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed creating project blocker")

        raise HTTPException(
            status_code=503,
            detail="Project blocker creation is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def list_project_blockers(*, project_id: int, response: Response, blocker_status: BlockerStatus | None, limit: int, offset: int, current_user: User, db: Session):
    try:
        project = get_project_for_comments(
            project_id=project_id,
            current_user=current_user,
            db=db,
        )

        statement = select(Blocker).where(
            Blocker.project_id == project.id,
            Blocker.task_id.is_(None),
        )

        if blocker_status is not None:
            statement = statement.where(
                Blocker.status == blocker_status
            )

        statement = (
            statement
            .order_by(Blocker.created_at.desc(), Blocker.id.desc())
            .offset(offset)
            .limit(limit)
        )

        blockers = db.scalars(statement).all()

        result = [
            BlockerOut.model_validate(blocker)
            for blocker in blockers
        ]

    except SQLAlchemyError:
        logger.error("Database operation failed listing project blockers")

        raise HTTPException(
            status_code=503,
            detail="Project blocker listing is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result
