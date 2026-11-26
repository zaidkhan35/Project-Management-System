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
from app.schemas.task_coverage import (
    TaskCoverageCreate,
    TaskCoverageOut,
)
from app.services import task_coverage as coverage_service
from database import get_db
from model import CoverageStatus, User
from app.services.coverage_activation import (
    activate_coverage as activate_coverage_service,
)
from app.services.coverage_return import (
    return_coverage as return_coverage_service,
)
from app.schemas.task_coverage import TaskCoverageReplacementChange

from app.services.coverage_replacement import (
    change_coverage_replacement as change_coverage_replacement_service,
)
router = APIRouter(
    tags=["Task Coverage"],
)


# ============================================================
# WRITE REQUEST HEADER
# ============================================================

def require_write_header(
    x_requested_with: str = Header(default=""),
) -> None:
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
            headers={"Cache-Control": "no-store"},
        )


# ============================================================
# CREATE COVERAGE PLAN
# Saves a scheduled plan; does not transfer ownership yet.
# ============================================================

@router.post(
    "/tasks/{task_id}/coverage",
    response_model=TaskCoverageOut,
    status_code=201,
    dependencies=[Depends(require_write_header)],
)
def create_coverage_plan(
    data: TaskCoverageCreate,
    response: Response,
    task_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = coverage_service.create_coverage_plan(
        db=db,
        task_id=task_id,
        data=data,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result


# ============================================================
# CANCEL SCHEDULED COVERAGE
# ============================================================

@router.post(
    "/task-coverages/{coverage_id}/cancel",
    response_model=TaskCoverageOut,
    dependencies=[Depends(require_write_header)],
)
def cancel_scheduled_coverage(
    response: Response,
    coverage_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = coverage_service.cancel_scheduled_coverage(
        db=db,
        coverage_id=coverage_id,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result




# ============================================================
# ACTIVATE SCHEDULED COVERAGE
# ============================================================

@router.post(
    "/task-coverages/{coverage_id}/activate",
    response_model=TaskCoverageOut,
    dependencies=[Depends(require_write_header)],
)
def activate_coverage(
    response: Response,
    coverage_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = activate_coverage_service(
        db=db,
        coverage_id=coverage_id,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result



# ============================================================
# VIEW COVERAGE HISTORY FOR A TASK
# ============================================================

@router.get(
    "/tasks/{task_id}/coverage",
    response_model=list[TaskCoverageOut],
)
def list_task_coverage(
    response: Response,
    task_id: int = Path(gt=0),
    coverage_status: CoverageStatus | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = coverage_service.list_task_coverage(
        db=db,
        task_id=task_id,
        current_user=current_user,
        coverage_status=coverage_status,
        limit=limit,
        offset=offset,
    )

    response.headers["Cache-Control"] = "no-store"

    return result




# ============================================================
# RETURN ACTIVE COVERAGE
# ============================================================

@router.post(
    "/task-coverages/{coverage_id}/return",
    response_model=TaskCoverageOut,
    dependencies=[Depends(require_write_header)],
)
def return_coverage(
    response: Response,
    coverage_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = return_coverage_service(
        db=db,
        coverage_id=coverage_id,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result




# ============================================================
# CHANGE ACTIVE COVERAGE REPLACEMENT
#
# Manager only.
# Transfers remaining work and records assignment history.
# ============================================================

@router.patch(
    "/task-coverages/{coverage_id}/replacement",
    response_model=TaskCoverageOut,
    dependencies=[Depends(require_write_header)],
)
def change_coverage_replacement(
    data: TaskCoverageReplacementChange,
    response: Response,
    coverage_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = change_coverage_replacement_service(
        db=db,
        coverage_id=coverage_id,
        data=data,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result