"""Comments API endpoints."""

from fastapi import Depends, Header, Query, Response
from sqlalchemy.orm import Session
from database import get_db
from model import User
from app.schemas.core.comments import CommentCreate
from app.schemas.core.comments import CommentOut
from app.schemas.core.comments import CommentUpdate
from app.dependencies import get_current_user
from fastapi import APIRouter
from app.services.core import comments as service

router = APIRouter()


@router.post('/projects/{project_id}/comments', response_model=CommentOut, status_code=201)
def create_project_comment(project_id: int, data: CommentCreate, response: Response, current_user: User=Depends(get_current_user), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.create_project_comment(project_id=project_id, data=data, response=response, current_user=current_user, db=db, x_requested_with=x_requested_with)


@router.get('/projects/{project_id}/comments', response_model=list[CommentOut])
def list_project_comments(project_id: int, response: Response, limit: int=Query(default=20, ge=1, le=100), offset: int=Query(default=0, ge=0), current_user: User=Depends(get_current_user), db: Session=Depends(get_db)):
    return service.list_project_comments(project_id=project_id, response=response, limit=limit, offset=offset, current_user=current_user, db=db)


@router.post('/tasks/{task_id}/comments', response_model=CommentOut, status_code=201)
def create_task_comment(task_id: int, data: CommentCreate, response: Response, current_user: User=Depends(get_current_user), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.create_task_comment(task_id=task_id, data=data, response=response, current_user=current_user, db=db, x_requested_with=x_requested_with)


@router.get('/tasks/{task_id}/comments', response_model=list[CommentOut])
def list_task_comments(task_id: int, response: Response, limit: int=Query(default=20, ge=1, le=100), offset: int=Query(default=0, ge=0), current_user: User=Depends(get_current_user), db: Session=Depends(get_db)):
    return service.list_task_comments(task_id=task_id, response=response, limit=limit, offset=offset, current_user=current_user, db=db)


@router.patch('/comments/{comment_id}', response_model=CommentOut)
def edit_comment(comment_id: int, data: CommentUpdate, response: Response, current_user: User=Depends(get_current_user), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.edit_comment(comment_id=comment_id, data=data, response=response, current_user=current_user, db=db, x_requested_with=x_requested_with)


@router.delete('/comments/{comment_id}')
def delete_comment(comment_id: int, response: Response, current_user: User=Depends(get_current_user), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.delete_comment(comment_id=comment_id, response=response, current_user=current_user, db=db, x_requested_with=x_requested_with)
