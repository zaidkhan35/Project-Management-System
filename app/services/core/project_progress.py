"""Project Progress operations extracted from main.py.

Route inputs are supplied explicitly; existing transactions and HTTP behavior
are preserved, including cookies, response headers and permission checks.
"""

from fastapi import HTTPException, Response
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from model import Project, User, Task, TaskStatus, ProjectScopeEvent, TaskProgressUpdate
from app.schemas.core.project_progress import ProjectProgressOut
from app.schemas.core.project_progress import ProjectScopeEventOut
from model import Blocker, BlockerStatus
import logging

logger = logging.getLogger(__name__)


def get_project_progress(*, project_id: int, response: Response, current_user: User, db: Session):
    if project_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Project ID must be greater than zero",
        )

    try:
        existing_project_id = db.scalar(
            select(Project.id).where(
                Project.id == project_id
            )
        )

        if existing_project_id is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found",
                headers={"Cache-Control": "no-store"},
            )

        latest_progress = (
            select(TaskProgressUpdate.progress_percent)
            .where(TaskProgressUpdate.task_id == Task.id)
            .order_by(
                TaskProgressUpdate.sequence_number.desc()
            )
            .limit(1)
            .correlate(Task)
            .scalar_subquery()
        )

        # No pagination: the calculation must include every
        # non-archived main task in this project.
        rows = db.execute(
            select(
                Task.id,
                Task.status,
                latest_progress.label("progress_percent"),
            )
            .where(
                Task.project_id == project_id,
                Task.parent_task_id.is_(None),
                Task.archived_at.is_(None),
            )
        ).all()

        main_task_count = len(rows)
        completed_count = 0
        total_progress = 0

        for task_id, task_status, progress_percent in rows:
            if progress_percent is None:
                logger.error(
                    "Missing progress history for task %s",
                    task_id,
                )

                raise HTTPException(
                    status_code=503,
                    detail="Project task progress history is incomplete",
                    headers={"Cache-Control": "no-store"},
                )

            total_progress += progress_percent

            if task_status == TaskStatus.done:
                completed_count += 1

        project_percentage = None

        if main_task_count > 0:
            project_percentage = round(
                total_progress / main_task_count,
                2,
            )

        # Include archived main tasks when locating scope events,
        # so removing work does not hide its scope-change record.
        all_main_task_ids = select(Task.id).where(
            Task.project_id == project_id,
            Task.parent_task_id.is_(None),
        )

        latest_scope_event = db.scalar(
            select(ProjectScopeEvent)
            .where(
                or_(
                    ProjectScopeEvent.project_id == project_id,
                    ProjectScopeEvent.task_id.in_(all_main_task_ids),
                )
            )
            .order_by(
                ProjectScopeEvent.created_at.desc(),
                ProjectScopeEvent.id.desc(),
            )
            .limit(1)
        )

        scope_output = None

        if latest_scope_event is not None:
            scope_output = ProjectScopeEventOut.model_validate(
                latest_scope_event
            )

        blocked_ids = list(db.scalars(select(Blocker.task_id).where(
            Blocker.task_id.in_([row[0] for row in rows]), Blocker.status == BlockerStatus.open
        ).distinct()).all())
        counts = {"done": 0, "in_progress": 0, "blocked": 0, "todo": 0}
        for task_id, task_status, _ in rows:
            category = "done" if task_status == TaskStatus.done else "blocked" if task_id in blocked_ids else "in_progress" if task_status in (TaskStatus.in_progress, TaskStatus.in_review) else "todo"
            counts[category] += 1
        result = ProjectProgressOut(
            status_counts=counts,
            blocked_task_ids=blocked_ids,
            project_id=project_id,
            main_task_count=main_task_count,
            completed_main_task_count=completed_count,
            progress_percent=project_percentage,
            latest_scope_event=scope_output,
        )

    except SQLAlchemyError:
        logger.error("Database operation failed reading project progress")

        raise HTTPException(
            status_code=503,
            detail="Project progress is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result
