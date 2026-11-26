"""Project membership API endpoints."""

from fastapi import (
    APIRouter,
    Depends,
    Header,
    Path,
    Query,
    Response,
)
from sqlalchemy.orm import Session

from app.dependencies import get_current_user, require_manager
from app.schemas.core.project_memberships import (
    ProjectMembershipCreate,
    ProjectMembershipOut,
)
from app.services.core import project_memberships as service
from database import get_db
from model import User


router = APIRouter(tags=["Project Memberships"])


# ============================================================
# ADD MEMBER — MANAGER ONLY
# ============================================================

@router.post(
    "/projects/{project_id}/members",
    response_model=ProjectMembershipOut,
    status_code=201,
)
def add_project_member(
    data: ProjectMembershipCreate,
    response: Response,
    project_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
    x_requested_with: str = Header(default=""),
):
    return service.add_project_member(
        project_id=project_id,
        data=data,
        response=response,
        current_manager=current_manager,
        db=db,
        x_requested_with=x_requested_with,
    )


# ============================================================
# LIST MEMBERS — AUTHENTICATED USERS
# ============================================================

@router.get(
    "/projects/{project_id}/members",
    response_model=list[ProjectMembershipOut],
)
def list_project_members(
    response: Response,
    project_id: int = Path(gt=0),
    include_history: bool = False,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.list_project_members(
        project_id=project_id,
        response=response,
        include_history=include_history,
        limit=limit,
        offset=offset,
        current_user=current_user,
        db=db,
    )


# ============================================================
# REMOVE MEMBER — MANAGER ONLY
# ============================================================

@router.delete(
    "/projects/{project_id}/members/{user_id}",
    response_model=ProjectMembershipOut,
)
def remove_project_member(
    response: Response,
    project_id: int = Path(gt=0),
    user_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
    x_requested_with: str = Header(default=""),
):
    return service.remove_project_member(
        project_id=project_id,
        user_id=user_id,
        response=response,
        current_manager=current_manager,
        db=db,
        x_requested_with=x_requested_with,
    )