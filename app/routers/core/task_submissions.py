"""Task Submissions API endpoints."""

from fastapi import Depends, Header, Query, Response
from sqlalchemy.orm import Session
from database import get_db
from model import User
from app.schemas.core.task_submissions import TaskSubmit
from app.schemas.core.task_submissions import TaskSubmissionOut
from app.schemas.core.task_submissions import TaskSubmissionHistoryOut
from app.dependencies import get_current_user
from fastapi import APIRouter
from app.services.core import task_submissions as service

router = APIRouter()


@router.post('/tasks/{task_id}/submit', response_model=TaskSubmissionOut, status_code=201)
def submit_task(task_id: int, data: TaskSubmit, response: Response, current_user: User=Depends(get_current_user), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.submit_task(task_id=task_id, data=data, response=response, current_user=current_user, db=db, x_requested_with=x_requested_with)


@router.get('/tasks/{task_id}/submissions', response_model=list[TaskSubmissionHistoryOut])
def get_task_submission_history(task_id: int, response: Response, limit: int=Query(default=20, ge=1, le=100), offset: int=Query(default=0, ge=0), current_user: User=Depends(get_current_user), db: Session=Depends(get_db)):
    return service.get_task_submission_history(task_id=task_id, response=response, limit=limit, offset=offset, current_user=current_user, db=db)
