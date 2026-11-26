"""Task Reviews API endpoints."""

from fastapi import Depends, Header, Response
from sqlalchemy.orm import Session
from database import get_db
from model import User
from app.schemas.core.task_reviews import TaskReviewCreate
from app.schemas.core.task_reviews import TaskReviewOut
from app.dependencies import get_current_user
from fastapi import APIRouter
from app.services.core import task_reviews as service

router = APIRouter()


@router.post('/task-submissions/{submission_id}/review', response_model=TaskReviewOut, status_code=201)
def review_task_submission(submission_id: int, data: TaskReviewCreate, response: Response, current_user: User=Depends(get_current_user), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.review_task_submission(submission_id=submission_id, data=data, response=response, current_user=current_user, db=db, x_requested_with=x_requested_with)
