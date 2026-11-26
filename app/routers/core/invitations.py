"""Invitations API endpoints."""

from fastapi import Depends, Header, Response
from sqlalchemy.orm import Session
from database import get_db
from model import User
from app.schemas.core.invitations import InvitationAccept
from app.schemas.core.invitations import InvitationCreateOut
from app.schemas.core.users import UserInvite
from app.dependencies import require_manager
from fastapi import APIRouter
from app.services.core import invitations as service

router = APIRouter()


@router.post('/users/invitations', response_model=InvitationCreateOut, status_code=201)
def create_account_invitation(data: UserInvite, response: Response, current_manager: User=Depends(require_manager), db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.create_account_invitation(data=data, response=response, current_manager=current_manager, db=db, x_requested_with=x_requested_with)


@router.post('/auth/accept-invitation')
def accept_invitation(data: InvitationAccept, response: Response, db: Session=Depends(get_db), x_requested_with: str=Header(default='')):
    return service.accept_invitation(data=data, response=response, db=db, x_requested_with=x_requested_with)
