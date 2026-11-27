"""Project Progress API endpoints."""

from fastapi import Depends, Response, Query
from sqlalchemy.orm import Session
from database import get_db
from model import User
from app.schemas.core.project_progress import ProjectProgressOut, ProjectScopeEventOut
from app.dependencies import get_current_user
from fastapi import APIRouter
from app.services.core import project_progress as service

router = APIRouter()


@router.get('/projects/{project_id}/progress', response_model=ProjectProgressOut)
def get_project_progress(project_id: int, response: Response, current_user: User=Depends(get_current_user), db: Session=Depends(get_db)):
    return service.get_project_progress(project_id=project_id, response=response, current_user=current_user, db=db)


@router.get('/projects/{project_id}/scope-history', response_model=list[ProjectScopeEventOut])
def scope_history(project_id: int, response: Response, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0), current_user: User=Depends(get_current_user), db: Session=Depends(get_db)):
    from sqlalchemy import select, or_
    from model import Task, ProjectScopeEvent
    from app.services.core.discussion_access import get_project_for_comments
    get_project_for_comments(project_id=project_id, current_user=current_user, db=db, for_write=False)
    ids = select(Task.id).where(Task.project_id == project_id, Task.parent_task_id.is_(None))
    response.headers["Cache-Control"] = "no-store"
    return db.scalars(select(ProjectScopeEvent).where(or_(ProjectScopeEvent.project_id == project_id, ProjectScopeEvent.task_id.in_(ids))).order_by(ProjectScopeEvent.created_at.desc(), ProjectScopeEvent.id.desc()).limit(limit).offset(offset)).all()
