"""Project Queries operations extracted from main.py.

Route inputs are supplied explicitly; existing transactions and HTTP behavior
are preserved, including cookies, response headers and permission checks.
"""

from sqlalchemy import or_, select
from model import Task, Blocker, BlockerStatus



def open_project_blockers_statement(project_id: int):
    main_task_ids = (
        select(Task.id)
        .where(
            Task.project_id == project_id,
            Task.parent_task_id.is_(None),
        )
        .correlate(None)
    )

    project_task_ids = (
        select(Task.id)
        .where(
            or_(
                Task.project_id == project_id,
                Task.parent_task_id.in_(main_task_ids),
            )
        )
        .correlate(None)
    )

    return select(Blocker.id).where(
        Blocker.status == BlockerStatus.open,
        or_(
            Blocker.project_id == project_id,
            Blocker.task_id.in_(project_task_ids),
        ),
    )
