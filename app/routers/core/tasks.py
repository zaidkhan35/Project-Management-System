"""Tasks API endpoints."""

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Path,
    Query,
    Response,
)
from sqlalchemy.orm import Session

from app.dependencies import get_current_user, require_manager
from app.schemas.core.tasks import (
    MainTaskCreate,
    MainTaskOut,
    TaskDetailsOut,
    TaskDetailsUpdate,
)
from app.services.core import tasks as service
from app.services.core import task_details as details_service
from database import get_db
from model import TaskStatus, User


router = APIRouter()


def require_write_header(
    x_requested_with: str = Header(default=""),
) -> None:
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
            headers={"Cache-Control": "no-store"},
        )


@router.post(
    "/projects/{project_id}/tasks",
    response_model=MainTaskOut,
    status_code=201,
)
def create_main_task(
    project_id: int,
    data: MainTaskCreate,
    response: Response,
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
    x_requested_with: str = Header(default=""),
):
    return service.create_main_task(
        project_id=project_id,
        data=data,
        response=response,
        current_manager=current_manager,
        db=db,
        x_requested_with=x_requested_with,
    )


@router.get(
    "/projects/{project_id}/tasks",
    response_model=list[MainTaskOut],
)
def list_main_tasks(
    project_id: int,
    response: Response,
    task_status: TaskStatus | None = None,
    include_archived: bool = False,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.list_main_tasks(
        project_id=project_id,
        response=response,
        task_status=task_status,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
        current_user=current_user,
        db=db,
    )


@router.put(
    "/tasks/{task_id}/details",
    response_model=TaskDetailsOut,
    dependencies=[Depends(require_write_header)],
)
def update_task_details(
    data: TaskDetailsUpdate,
    response: Response,
    task_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = details_service.update_task_details(
        db=db,
        task_id=task_id,
        data=data,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result