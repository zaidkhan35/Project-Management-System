from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.dependencies import require_manager
from app.schemas.report_requirement_coverage import (
    ReportRequirementCoverageOut,
)
from app.services.report_requirement_coverage import (
    get_today_requirement_coverage,
)
from database import get_db
from model import User


router = APIRouter(
    prefix="/report-requirements",
    tags=["Requirement Completeness"],
)


# ============================================================
# CHECK TODAY'S REQUIREMENT COMPLETENESS
#
# Manager only.
# The service determines today's date using the office timezone.
#
# Read-only: no write-request header is required.
# ============================================================

@router.get(
    "/coverage/today",
    response_model=ReportRequirementCoverageOut,
)
def get_requirement_coverage_today(
    response: Response,
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = get_today_requirement_coverage(
        db=db,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result