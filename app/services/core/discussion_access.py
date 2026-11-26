"""Discussion Access operations extracted from main.py.

Route inputs are supplied explicitly; existing transactions and HTTP behavior
are preserved, including cookies, response headers and permission checks.
"""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from model import Project, ProjectStatus, User, UserRole, Task, ProjectMembership



def get_project_for_comments(
    project_id: int,
    current_user: User,
    db: Session,
    for_write: bool = False,
) -> Project:
    if project_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Project ID must be greater than zero",
        )

    statement = select(Project).where(
        Project.id == project_id
    )

    if for_write:
        statement = statement.with_for_update()

    project = db.scalar(statement)

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    if current_user.role != UserRole.admin_manager:
        membership_id = db.scalar(
            select(ProjectMembership.id)
            .where(
                ProjectMembership.project_id == project.id,
                ProjectMembership.user_id == current_user.id,
                ProjectMembership.left_at.is_(None),
            )
        )

        if membership_id is None:
            raise HTTPException(
                status_code=403,
                detail="Only managers and current project members can access comments and blockers",
            )

    if for_write and project.status == ProjectStatus.archived:
        raise HTTPException(
            status_code=409,
            detail="Archived projects are read-only",
        )

    return project


def get_task_for_comments(
    task_id: int,
    current_user: User,
    db: Session,
    for_write: bool = False,
    allow_archived_task: bool = False,
) -> Task:
    if task_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Task ID must be greater than zero",
        )

    task_info = db.execute(
        select(Task.project_id, Task.parent_task_id)
        .where(Task.id == task_id)
    ).first()

    if task_info is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found",
        )

    main_task_id = task_info.parent_task_id or task_id

    if task_info.parent_task_id is None:
        project_id = task_info.project_id
    else:
        project_id = db.scalar(
            select(Task.project_id)
            .where(
                Task.id == main_task_id,
                Task.parent_task_id.is_(None),
            )
        )

    if project_id is None:
        raise HTTPException(
            status_code=409,
            detail="Task hierarchy is invalid",
        )

    # On writes, lock project before locking its tasks.
    project = get_project_for_comments(
        project_id=project_id,
        current_user=current_user,
        db=db,
        for_write=for_write,
    )

    main_statement = select(Task).where(
        Task.id == main_task_id,
        Task.project_id == project.id,
        Task.parent_task_id.is_(None),
    )

    if for_write:
        main_statement = main_statement.with_for_update()

    main_task = db.scalar(main_statement)

    if main_task is None:
        raise HTTPException(
            status_code=409,
            detail="Task hierarchy is invalid",
        )

    if task_id == main_task.id:
        task = main_task
    else:
        task_statement = select(Task).where(
            Task.id == task_id,
            Task.parent_task_id == main_task.id,
        )

        if for_write:
            task_statement = task_statement.with_for_update()

        task = db.scalar(task_statement)

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found",
        )

    if for_write and not allow_archived_task and (
        main_task.archived_at is not None
        or task.archived_at is not None
    ):
        raise HTTPException(
            status_code=409,
            detail="Archived tasks cannot receive new comments",
        )

    return task
