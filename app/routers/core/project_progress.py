"""Project Progress API endpoints."""

from fastapi import Depends, Response
from sqlalchemy.orm import Session
from database import get_db
from model import User
from app.schemas.core.project_progress import ProjectProgressOut
from app.dependencies import get_current_user
from fastapi import APIRouter
from app.services.core import project_progress as service

router = APIRouter()


@router.get('/projects/{project_id}/progress', response_model=ProjectProgressOut)
def get_project_progress(project_id: int, response: Response, current_user: User=Depends(get_current_user), db: Session=Depends(get_db)):
    return service.get_project_progress(project_id=project_id, response=response, current_user=current_user, db=db)
