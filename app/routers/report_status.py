from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.dependencies import require_manager
from app.schemas.report_status import EmployeeReportStatusOut
from app.services.report_status import list_employee_report_statuses
from database import get_db
from model import User


router = APIRouter(
    prefix="/daily-reports",
    tags=["Reporting Status"],
)


# ============================================================
# MANAGER VIEWS EMPLOYEE REPORTING STATUSES
#
# A reporting date is required.
# Optionally filter by employee.
#
# Read-only: no write-request header is required.
# ============================================================

@router.get(
    "/status",
    response_model=list[EmployeeReportStatusOut],
)
def get_employee_report_statuses(
    response: Response,
    on_date: date = Query(...),
    employee_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = list_employee_report_statuses(
        db=db,
        on_date=on_date,
        current_manager=current_manager,
        employee_id=employee_id,
        limit=limit,
        offset=offset,
    )

    response.headers["Cache-Control"] = "no-store"

    return result