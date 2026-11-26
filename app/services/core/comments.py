"""Comments operations extracted from main.py.

Route inputs are supplied explicitly; existing transactions and HTTP behavior
are preserved, including cookies, response headers and permission checks.
"""

from datetime import datetime, timezone
from fastapi import HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from model import AuditEvent, User, UserRole, Comment
from app.schemas.core.comments import CommentCreate
from app.schemas.core.comments import CommentOut
from app.schemas.core.comments import CommentUpdate
from app.services.core.discussion_access import get_project_for_comments
from app.services.core.discussion_access import get_task_for_comments
import logging

logger = logging.getLogger(__name__)


def create_project_comment(*, project_id: int, data: CommentCreate, response: Response, current_user: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    try:
        project = get_project_for_comments(
            project_id=project_id,
            current_user=current_user,
            db=db,
            for_write=True,
        )

        comment = Comment(
            project_id=project.id,
            task_id=None,
            author_id=current_user.id,
            body=data.body,
            edited_at=None,
            deleted_at=None,
            deleted_by=None,
        )

        db.add(comment)
        db.flush()

        db.add(
            AuditEvent(
                actor_id=current_user.id,
                action="project_comment_created",
                record_type="comment",
                record_id=comment.id,
                change_summary={
                    "project_id": project.id,
                },
            )
        )

        result = CommentOut.model_validate(comment)

        db.commit()

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed creating project comment")

        raise HTTPException(
            status_code=503,
            detail="Comment creation is temporarily unavailable",
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def list_project_comments(*, project_id: int, response: Response, limit: int, offset: int, current_user: User, db: Session):
    try:
        project = get_project_for_comments(
            project_id=project_id,
            current_user=current_user,
            db=db,
        )

        comments = db.scalars(
            select(Comment)
            .where(
                Comment.project_id == project.id,
                Comment.task_id.is_(None),
                Comment.deleted_at.is_(None),
            )
            .order_by(Comment.created_at.desc(), Comment.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()

        result = [
            CommentOut.model_validate(comment)
            for comment in comments
        ]

    except SQLAlchemyError:
        logger.error("Database operation failed listing project comments")

        raise HTTPException(
            status_code=503,
            detail="Comments are temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def create_task_comment(*, task_id: int, data: CommentCreate, response: Response, current_user: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    try:
        task = get_task_for_comments(
            task_id=task_id,
            current_user=current_user,
            db=db,
            for_write=True,
        )

        # Store only task_id. The project is derived from the task.
        comment = Comment(
            project_id=None,
            task_id=task.id,
            author_id=current_user.id,
            body=data.body,
            edited_at=None,
            deleted_at=None,
            deleted_by=None,
        )

        db.add(comment)
        db.flush()

        db.add(
            AuditEvent(
                actor_id=current_user.id,
                action="task_comment_created",
                record_type="comment",
                record_id=comment.id,
                change_summary={
                    "task_id": task.id,
                },
            )
        )

        result = CommentOut.model_validate(comment)

        db.commit()

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed creating task comment")

        raise HTTPException(
            status_code=503,
            detail="Comment creation is temporarily unavailable",
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def list_task_comments(*, task_id: int, response: Response, limit: int, offset: int, current_user: User, db: Session):
    try:
        task = get_task_for_comments(
            task_id=task_id,
            current_user=current_user,
            db=db,
        )

        comments = db.scalars(
            select(Comment)
            .where(
                Comment.task_id == task.id,
                Comment.project_id.is_(None),
                Comment.deleted_at.is_(None),
            )
            .order_by(Comment.created_at.desc(), Comment.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()

        result = [
            CommentOut.model_validate(comment)
            for comment in comments
        ]

    except SQLAlchemyError:
        logger.error("Database operation failed listing task comments")

        raise HTTPException(
            status_code=503,
            detail="Comments are temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def get_comment_for_change(
    comment_id: int,
    current_user: User,
    db: Session,
) -> Comment:
    if comment_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Comment ID must be greater than zero",
        )

    comment_info = db.execute(
        select(Comment.project_id, Comment.task_id)
        .where(Comment.id == comment_id)
    ).first()

    if comment_info is None:
        raise HTTPException(
            status_code=404,
            detail="Comment not found",
        )

    if comment_info.project_id is not None:
        get_project_for_comments(
            project_id=comment_info.project_id,
            current_user=current_user,
            db=db,
            for_write=True,
        )
    elif comment_info.task_id is not None:
        get_task_for_comments(
            task_id=comment_info.task_id,
            current_user=current_user,
            db=db,
            for_write=True,
        )
    else:
        raise HTTPException(
            status_code=409,
            detail="Comment target is invalid",
        )

    comment = db.scalar(
        select(Comment)
        .where(Comment.id == comment_id)
        .with_for_update()
    )

    if comment is None or comment.deleted_at is not None:
        raise HTTPException(
            status_code=404,
            detail="Comment not found",
        )

    return comment


def edit_comment(*, comment_id: int, data: CommentUpdate, response: Response, current_user: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    try:
        comment = get_comment_for_change(
            comment_id=comment_id,
            current_user=current_user,
            db=db,
        )

        if comment.author_id != current_user.id:
            raise HTTPException(
                status_code=403,
                detail="Only the author can edit this comment",
            )

        if comment.body != data.body:
            comment.body = data.body
            comment.edited_at = datetime.now(timezone.utc)

            db.add(
                AuditEvent(
                    actor_id=current_user.id,
                    action="comment_edited",
                    record_type="comment",
                    record_id=comment.id,
                    change_summary={
                        "project_id": comment.project_id,
                        "task_id": comment.task_id,
                    },
                )
            )

        db.flush()

        result = CommentOut.model_validate(comment)

        db.commit()

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed editing comment")

        raise HTTPException(
            status_code=503,
            detail="Comment editing is temporarily unavailable",
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def delete_comment(*, comment_id: int, response: Response, current_user: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    try:
        comment = get_comment_for_change(
            comment_id=comment_id,
            current_user=current_user,
            db=db,
        )

        if (
            comment.author_id != current_user.id
            and current_user.role != UserRole.admin_manager
        ):
            raise HTTPException(
                status_code=403,
                detail="Only the author or a manager can delete this comment",
            )

        comment.deleted_at = datetime.now(timezone.utc)
        comment.deleted_by = current_user.id

        db.add(
            AuditEvent(
                actor_id=current_user.id,
                action="comment_deleted",
                record_type="comment",
                record_id=comment.id,
                change_summary={
                    "project_id": comment.project_id,
                    "task_id": comment.task_id,
                },
            )
        )

        db.commit()

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed deleting comment")

        raise HTTPException(
            status_code=503,
            detail="Comment deletion is temporarily unavailable",
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return {
        "message": "Comment deleted successfully",
    }
