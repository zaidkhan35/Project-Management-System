"""Manager-only user API endpoints."""

from fastapi import (
    APIRouter,
    Depends,
    Header,
    Path,
    Query,
    Response,
)
from sqlalchemy.orm import Session

from app.dependencies import require_manager
from app.schemas.core.users import UserOut
from app.services.core import users as service
from database import get_db
from model import User, UserRole


router = APIRouter(tags=["Users"])


# ============================================================
# LIST USERS
# ============================================================

@router.get(
    "/users",
    response_model=list[UserOut],
)
def list_users(
    response: Response,
    is_active: bool | None = None,
    role: UserRole | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    return service.list_users(
        response=response,
        is_active=is_active,
        role=role,
        limit=limit,
        offset=offset,
        current_manager=current_manager,
        db=db,
    )


# ============================================================
# DEACTIVATE EMPLOYEE
# ============================================================

@router.post(
    "/users/{user_id}/deactivate",
    response_model=UserOut,
)
def deactivate_employee(
    response: Response,
    user_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
    x_requested_with: str = Header(default=""),
):
    return service.deactivate_employee(
        user_id=user_id,
        response=response,
        current_manager=current_manager,
        db=db,
        x_requested_with=x_requested_with,
    )


# ============================================================
# REACTIVATE EMPLOYEE
# ============================================================

@router.post(
    "/users/{user_id}/reactivate",
    response_model=UserOut,
)
def reactivate_employee(
    response: Response,
    user_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
    x_requested_with: str = Header(default=""),
):
    return service.reactivate_employee(
        user_id=user_id,
        response=response,
        current_manager=current_manager,
        db=db,
        x_requested_with=x_requested_with,
    )