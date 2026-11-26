"""Authentication API endpoints."""

from fastapi import Depends, Header, Request, Response
from sqlalchemy.orm import Session
from database import get_db
from model import User
from app.schemas.core.authentication import LoginRequest
from app.schemas.core.users import UserOut
from app.dependencies import get_current_user, require_manager
from fastapi import APIRouter
from app.services.core import authentication as service

router = APIRouter()


@router.post('/auth/login', response_model=UserOut)
def login(data: LoginRequest, response: Response, db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.login(data=data, response=response, db=db, x_requested_with=x_requested_with)


@router.get('/auth/me', response_model=UserOut)
def get_my_account(response: Response, current_user: User=Depends(get_current_user)):
    return service.get_my_account(response=response, current_user=current_user)


@router.post('/auth/logout')
def logout(request: Request, response: Response, db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.logout(request=request, response=response, db=db, x_requested_with=x_requested_with)


@router.get('/auth/manager-check')
def manager_access_check(response: Response, current_manager: User=Depends(require_manager)):
    return service.manager_access_check(response=response, current_manager=current_manager)
