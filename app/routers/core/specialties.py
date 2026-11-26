"""Specialties API endpoints."""

from fastapi import Depends, Header, Response
from sqlalchemy.orm import Session
from database import get_db
from model import User
from app.schemas.core.specialties import SpecialtyCreate
from app.schemas.core.specialties import SpecialtyOut
from app.schemas.core.specialties import SpecialtyStatusUpdate
from app.schemas.core.specialties import SpecialtyUpdate
from app.dependencies import get_current_user, require_manager
from fastapi import APIRouter
from app.services.core import specialties as service

router = APIRouter()


@router.post('/specialties', response_model=SpecialtyOut, status_code=201)
def create_specialty(data: SpecialtyCreate, response: Response, current_manager: User=Depends(require_manager), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.create_specialty(data=data, response=response, current_manager=current_manager, db=db, x_requested_with=x_requested_with)


@router.get('/specialties', response_model=list[SpecialtyOut])
def list_specialties(response: Response, include_inactive: bool=False, current_user: User=Depends(get_current_user), db: Session=Depends(get_db)):
    return service.list_specialties(response=response, include_inactive=include_inactive, current_user=current_user, db=db)


@router.put('/specialties/{specialty_id}', response_model=SpecialtyOut)
def rename_specialty(specialty_id: int, data: SpecialtyUpdate, response: Response, current_manager: User=Depends(require_manager), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.rename_specialty(specialty_id=specialty_id, data=data, response=response, current_manager=current_manager, db=db, x_requested_with=x_requested_with)


@router.patch('/specialties/{specialty_id}/status', response_model=SpecialtyOut)
def change_specialty_status(specialty_id: int, data: SpecialtyStatusUpdate, response: Response, current_manager: User=Depends(require_manager), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.change_specialty_status(specialty_id=specialty_id, data=data, response=response, current_manager=current_manager, db=db, x_requested_with=x_requested_with)
