"""Task Reviewers API endpoints."""

from fastapi import Depends, Header, Response
from sqlalchemy.orm import Session
from database import get_db
from model import User
from app.schemas.core.task_reviewers import TaskReviewerUpdate
from app.schemas.core.task_reviewers import TaskReviewerOut
from app.dependencies import require_manager
from fastapi import APIRouter
from app.services.core import task_reviewers as service

router = APIRouter()


@router.patch('/tasks/{task_id}/reviewer', response_model=TaskReviewerOut)
def change_subtask_reviewer(task_id: int, data: TaskReviewerUpdate, response: Response, current_manager: User=Depends(require_manager), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.change_subtask_reviewer(task_id=task_id, data=data, response=response, current_manager=current_manager, db=db, x_requested_with=x_requested_with)
