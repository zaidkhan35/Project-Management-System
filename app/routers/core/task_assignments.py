"""Task Assignments API endpoints."""

from fastapi import Depends, Header, Query, Response
from sqlalchemy.orm import Session
from database import get_db
from model import User
from app.schemas.core.task_assignments import TaskReassign
from app.schemas.core.task_assignments import TaskAssignmentOut
from app.dependencies import get_current_user, require_manager
from fastapi import APIRouter
from app.services.core import task_assignments as service

router = APIRouter()


@router.post('/tasks/{task_id}/reassign', response_model=TaskAssignmentOut, status_code=201)
def reassign_task(task_id: int, data: TaskReassign, response: Response, current_manager: User=Depends(require_manager), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.reassign_task(task_id=task_id, data=data, response=response, current_manager=current_manager, db=db, x_requested_with=x_requested_with)


@router.get('/tasks/{task_id}/assignments', response_model=list[TaskAssignmentOut])
def get_task_assignment_history(task_id: int, response: Response, limit: int=Query(default=20, ge=1, le=100), offset: int=Query(default=0, ge=0), current_user: User=Depends(get_current_user), db: Session=Depends(get_db)):
    return service.get_task_assignment_history(task_id=task_id, response=response, limit=limit, offset=offset, current_user=current_user, db=db)
