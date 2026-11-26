from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Path,
    Response,
)
from sqlalchemy.orm import Session

from app.dependencies import require_manager
from app.schemas.task_archive import TaskArchiveCreate, TaskArchiveOut
from app.services.task_archive import archive_task
from database import get_db
from model import User


router = APIRouter(
    prefix="/tasks",
    tags=["Task Archiving"],
)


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
    "/{task_id}/archive",
    response_model=TaskArchiveOut,
    dependencies=[Depends(require_write_header)],
)
def archive_task_endpoint(
    data: TaskArchiveCreate,
    response: Response,
    task_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = archive_task(
        db=db,
        task_id=task_id,
        data=data,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result