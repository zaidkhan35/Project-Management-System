"""Subtasks API endpoints."""

from fastapi import Depends, Header, Query, Response
from sqlalchemy.orm import Session
from database import get_db
from model import User, TaskStatus
from app.schemas.core.subtasks import SubtaskCreate
from app.schemas.core.subtasks import SubtaskOut
from app.dependencies import get_current_user
from fastapi import APIRouter
from app.services.core import subtasks as service

router = APIRouter()


@router.post('/tasks/{parent_task_id}/subtasks', response_model=SubtaskOut, status_code=201)
def create_subtask(parent_task_id: int, data: SubtaskCreate, response: Response, current_user: User=Depends(get_current_user), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.create_subtask(parent_task_id=parent_task_id, data=data, response=response, current_user=current_user, db=db, x_requested_with=x_requested_with)


@router.get('/tasks/{parent_task_id}/subtasks', response_model=list[SubtaskOut])
def list_subtasks(parent_task_id: int, response: Response, task_status: TaskStatus | None=None, include_archived: bool=False, limit: int=Query(default=20, ge=1, le=100), offset: int=Query(default=0, ge=0), current_user: User=Depends(get_current_user), db: Session=Depends(get_db)):
    return service.list_subtasks(parent_task_id=parent_task_id, response=response, task_status=task_status, include_archived=include_archived, limit=limit, offset=offset, current_user=current_user, db=db)
