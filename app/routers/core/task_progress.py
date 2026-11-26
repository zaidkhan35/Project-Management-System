"""Task Progress API endpoints."""

from fastapi import Depends, Header, Query, Response
from sqlalchemy.orm import Session
from database import get_db
from model import User
from app.schemas.core.task_progress import TaskProgressCreate
from app.schemas.core.task_progress import TaskProgressOut
from app.dependencies import get_current_user
from fastapi import APIRouter
from app.services.core import task_progress as service

router = APIRouter()


@router.post('/tasks/{task_id}/progress', response_model=TaskProgressOut)
def update_task_progress(task_id: int, data: TaskProgressCreate, response: Response, current_user: User=Depends(get_current_user), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.update_task_progress(task_id=task_id, data=data, response=response, current_user=current_user, db=db, x_requested_with=x_requested_with)


@router.get('/tasks/{task_id}/progress', response_model=list[TaskProgressOut])
def get_task_progress_history(task_id: int, response: Response, limit: int=Query(default=20, ge=1, le=100), offset: int=Query(default=0, ge=0), current_user: User=Depends(get_current_user), db: Session=Depends(get_db)):
    return service.get_task_progress_history(task_id=task_id, response=response, limit=limit, offset=offset, current_user=current_user, db=db)
