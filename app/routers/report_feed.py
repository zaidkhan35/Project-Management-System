from datetime import date

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.dependencies import get_current_user
from app.schemas.report_feed import (
    SubmittedReportDetailOut,
    SubmittedReportSummaryOut,
)
from app.services.report_details import get_submitted_report_detail
from app.services.report_feed import list_submitted_reports
from database import get_db
from model import User


router = APIRouter(
    prefix="/daily-reports",
    tags=["Shared Reports"],
)


# ============================================================
# SHARED SUBMITTED-REPORT LIST
# Filters refer to the reporting date, not submission time.
# ============================================================

@router.get(
    "/submitted",
    response_model=list[SubmittedReportSummaryOut],
)
def get_submitted_reports(
    response: Response,
    employee_id: int | None = Query(default=None, gt=0),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = list_submitted_reports(
        db=db,
        current_user=current_user,
        employee_id=employee_id,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
    )

    response.headers["Cache-Control"] = "no-store"

    return result


# ============================================================
# OPEN A SUBMITTED REPORT REVISION
#
# Includes submitted work entries and approved contributions.
# Drafts are excluded by the service.
#
# Read-only: no write-request header is required.
# ============================================================

@router.get(
    "/submitted/{revision_id}",
    response_model=SubmittedReportDetailOut,
)
def get_submitted_report(
    response: Response,
    revision_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = get_submitted_report_detail(
        db=db,
        revision_id=revision_id,
        current_user=current_user,
    )

    response.headers["Cache-Control"] = "no-store"

    return result