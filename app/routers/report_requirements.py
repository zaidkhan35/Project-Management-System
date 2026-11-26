from datetime import date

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
from app.schemas.report_requirements import ReportRequirementOut
from app.services.report_requirements import (
    ensure_today_report_requirement,
    list_report_requirements as list_report_requirements_service,
)
from app.schemas.report_requirement_recovery import (
    ReportRequirementRecoveryCreate,
)
from app.services.report_requirement_recovery import (
    recover_report_requirement,
)
from database import get_db
from model import RequirementState, User


router = APIRouter(
    prefix="/report-requirements",
    tags=["Report Requirements"],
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
# PREPARE TODAY'S REQUIREMENT
# Manager only.
# ============================================================

@router.post(
    "/users/{user_id}/today",
    response_model=ReportRequirementOut,
    dependencies=[Depends(require_write_header)],
)
def prepare_today_report_requirement(
    response: Response,
    user_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = ensure_today_report_requirement(
        db=db,
        user_id=user_id,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result


# ============================================================
# LIST SAVED REQUIREMENTS
#
# Employees: own records.
# Managers: all records or one selected employee.
# ============================================================

@router.get(
    "",
    response_model=list[ReportRequirementOut],
)
def list_report_requirements(
    response: Response,
    user_id: int | None = Query(default=None, gt=0),
    start_date: date | None = None,
    end_date: date | None = None,
    requirement_state: RequirementState | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = list_report_requirements_service(
        db=db,
        current_user=current_user,
        user_id=user_id,
        start_date=start_date,
        end_date=end_date,
        requirement_state=requirement_state,
        limit=limit,
        offset=offset,
    )

    response.headers["Cache-Control"] = "no-store"

    return result













# ============================================================
# RECOVER A MISSING HISTORICAL REQUIREMENT
#
# Manager only.
# Uses the existing write-header dependency.
#
# Returns 200 for both creation and an existing requirement.
# Existing requirements remain unchanged.
# ============================================================

@router.post(
    "/users/{user_id}/recover",
    response_model=ReportRequirementOut,
    dependencies=[Depends(require_write_header)],
)
def recover_historical_report_requirement(
    data: ReportRequirementRecoveryCreate,
    response: Response,
    user_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = recover_report_requirement(
        db=db,
        user_id=user_id,
        work_date=data.work_date,
        reason=data.reason,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result