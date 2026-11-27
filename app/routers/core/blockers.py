"""Blockers API endpoints."""

from fastapi import Depends, Header, Query, Response
from sqlalchemy.orm import Session
from database import get_db
from model import User, BlockerStatus
from app.schemas.core.blockers import BlockerCreate
from app.schemas.core.blockers import BlockerOut
from app.schemas.core.blockers import BlockerResolve
from app.schemas.core.blockers import BlockerReassign
from app.dependencies import get_current_user, require_manager
from fastapi import APIRouter
from app.services.core import blockers as service

router = APIRouter()


@router.post('/tasks/{task_id}/blockers', response_model=BlockerOut, status_code=201)
def create_task_blocker(task_id: int, data: BlockerCreate, response: Response, current_user: User=Depends(get_current_user), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.create_task_blocker(task_id=task_id, data=data, response=response, current_user=current_user, db=db, x_requested_with=x_requested_with)


@router.get('/tasks/{task_id}/blockers', response_model=list[BlockerOut])
def list_task_blockers(task_id: int, response: Response, blocker_status: BlockerStatus | None=None, limit: int=Query(default=20, ge=1, le=100), offset: int=Query(default=0, ge=0), current_user: User=Depends(get_current_user), db: Session=Depends(get_db)):
    return service.list_task_blockers(task_id=task_id, response=response, blocker_status=blocker_status, limit=limit, offset=offset, current_user=current_user, db=db)


@router.post('/blockers/{blocker_id}/resolve', response_model=BlockerOut)
def resolve_blocker(blocker_id: int, data: BlockerResolve, response: Response, current_user: User=Depends(get_current_user), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.resolve_blocker(blocker_id=blocker_id, data=data, response=response, current_user=current_user, db=db, x_requested_with=x_requested_with)


@router.patch('/blockers/{blocker_id}/responsible', response_model=BlockerOut)
def reassign_blocker(blocker_id: int, data: BlockerReassign, response: Response, current_manager: User=Depends(require_manager), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.reassign_blocker(blocker_id=blocker_id, data=data, response=response, current_manager=current_manager, db=db, x_requested_with=x_requested_with)


@router.post('/projects/{project_id}/blockers', response_model=BlockerOut, status_code=201)
def create_project_blocker(project_id: int, data: BlockerCreate, response: Response, current_manager: User=Depends(require_manager), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.create_project_blocker(project_id=project_id, data=data, response=response, current_manager=current_manager, db=db, x_requested_with=x_requested_with)


@router.get('/projects/{project_id}/blockers', response_model=list[BlockerOut])
def list_project_blockers(project_id: int, response: Response, blocker_status: BlockerStatus | None=None, limit: int=Query(default=20, ge=1, le=100), offset: int=Query(default=0, ge=0), current_user: User=Depends(get_current_user), db: Session=Depends(get_db)):
    return service.list_project_blockers(project_id=project_id, response=response, blocker_status=blocker_status, limit=limit, offset=offset, current_user=current_user, db=db)


@router.get("/blockers/responsible-for-me", response_model=list[BlockerOut])
def my_responsible_blockers(response: Response, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0), current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from sqlalchemy import select, func, exists
    from sqlalchemy.orm import aliased
    from model import Blocker, BlockerStatus, Task, ProjectMembership, UserRole
    parent = aliased(Task)
    task_project = select(func.coalesce(Task.project_id, parent.project_id)).outerjoin(parent, Task.parent_task_id == parent.id).where(Task.id == Blocker.task_id).correlate(Blocker).scalar_subquery()
    project = func.coalesce(Blocker.project_id, task_project)
    membership = exists(select(ProjectMembership.id).where(ProjectMembership.project_id == project, ProjectMembership.user_id == current_user.id, ProjectMembership.left_at.is_(None))).correlate(Blocker)
    statement = select(Blocker).where(Blocker.responsible_user_id == current_user.id, Blocker.status == BlockerStatus.open)
    if current_user.role != UserRole.admin_manager:
        statement = statement.where(membership)
    rows = db.scalars(statement.order_by(Blocker.created_at, Blocker.id).limit(limit).offset(offset)).all()
    response.headers["Cache-Control"] = "no-store"
    return rows
