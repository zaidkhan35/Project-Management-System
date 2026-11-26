"""System API endpoints."""

from fastapi import Depends
from sqlalchemy.orm import Session
from database import get_db
from fastapi import APIRouter
from app.services.core import system as service

router = APIRouter()


@router.get('/')
def home():
    return service.home()


@router.get('/health')
def health_check(db: Session=Depends(get_db)):
    return service.health_check(db=db)
