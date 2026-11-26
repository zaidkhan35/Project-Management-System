from datetime import date

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Query,
    Response,
)
from sqlalchemy.orm import Session

from app.dependencies import get_current_user, require_manager
from app.schemas.holidays import (
    HolidayCreate,
    HolidayOut,
    HolidayUpdate,
)
from app.services import holidays as holiday_service
from database import get_db
from model import User


router = APIRouter(
    prefix="/holidays",
    tags=["Office Holidays"],
)


# ============================================================
# CREATE HOLIDAY
# Admin/Manager only.
# ============================================================

@router.post(
    "",
    response_model=HolidayOut,
    status_code=201,
)
def create_holiday(
    data: HolidayCreate,
    response: Response,
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
    x_requested_with: str = Header(default=""),
):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    result = holiday_service.create_holiday(
        db=db,
        data=data,
        manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result


# ============================================================
# LIST HOLIDAYS
# Available to all authenticated users.
# ============================================================

@router.get(
    "",
    response_model=list[HolidayOut],
)
def list_holidays(
    response: Response,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = holiday_service.list_holidays(
        db=db,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
    )

    response.headers["Cache-Control"] = "no-store"

    return result


# ============================================================
# RENAME HOLIDAY
# Admin/Manager only. The holiday date remains unchanged.
# ============================================================

@router.patch(
    "/{holiday_id}",
    response_model=HolidayOut,
)
def rename_holiday(
    holiday_id: int,
    data: HolidayUpdate,
    response: Response,
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
    x_requested_with: str = Header(default=""),
):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    result = holiday_service.rename_holiday(
        db=db,
        holiday_id=holiday_id,
        data=data,
        manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result