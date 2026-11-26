"""Projects API endpoints."""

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
from app.schemas.core.projects import (
    ProjectCreate,
    ProjectOut,
    ProjectStatusUpdate,
    ProjectUpdate,
)
from app.services.core import projects as service
from database import get_db
from model import ProjectStatus, User


router = APIRouter(tags=["Projects"])


# ============================================================
# CREATE PROJECT — MANAGER ONLY
# ============================================================

@router.post(
    "/projects",
    response_model=ProjectOut,
    status_code=201,
)
def create_project(
    data: ProjectCreate,
    response: Response,
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
    x_requested_with: str = Header(default=""),
):
    return service.create_project(
        data=data,
        response=response,
        current_manager=current_manager,
        db=db,
        x_requested_with=x_requested_with,
    )


# ============================================================
# LIST PROJECTS — AUTHENTICATED USERS
# ============================================================

@router.get(
    "/projects",
    response_model=list[ProjectOut],
)
def list_projects(
    response: Response,
    project_status: ProjectStatus | None = None,
    include_archived: bool = False,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.list_projects(
        response=response,
        project_status=project_status,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
        current_user=current_user,
        db=db,
    )


# ============================================================
# GET PROJECT — AUTHENTICATED USERS
# ============================================================

@router.get(
    "/projects/{project_id}",
    response_model=ProjectOut,
)
def get_project(
    response: Response,
    project_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.get_project(
        project_id=project_id,
        response=response,
        current_user=current_user,
        db=db,
    )


# ============================================================
# UPDATE PROJECT DETAILS — MANAGER ONLY
# ============================================================

@router.put(
    "/projects/{project_id}",
    response_model=ProjectOut,
)
def update_project(
    data: ProjectUpdate,
    response: Response,
    project_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
    x_requested_with: str = Header(default=""),
):
    return service.update_project(
        project_id=project_id,
        data=data,
        response=response,
        current_manager=current_manager,
        db=db,
        x_requested_with=x_requested_with,
    )


# ============================================================
# CHANGE PROJECT STATUS — MANAGER ONLY
# ============================================================

@router.patch(
    "/projects/{project_id}/status",
    response_model=ProjectOut,
)
def change_project_status(
    data: ProjectStatusUpdate,
    response: Response,
    project_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
    x_requested_with: str = Header(default=""),
):
    return service.change_project_status(
        project_id=project_id,
        data=data,
        response=response,
        current_manager=current_manager,
        db=db,
        x_requested_with=x_requested_with,
    )