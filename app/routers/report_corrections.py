from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Path,
    Response,
)
from sqlalchemy.orm import Session

from app.dependencies import get_current_user
from app.schemas.daily_reports import DailyReportDraftOut
from app.schemas.report_corrections import ReportCorrectionCreate
from app.services.report_corrections import (
    create_my_report_correction as create_correction_service,
)
from database import get_db
from model import User


router = APIRouter(
    prefix="/daily-reports",
    tags=["Report Corrections"],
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
# CREATE OR RETURN MY CORRECTION DRAFT
#
# revision_id identifies the submitted revision being corrected.
#
# Returns 200 for both:
# - A newly created correction draft.
# - An existing correction draft returned after a retry.
# ============================================================

@router.post(
    "/revisions/{revision_id}/correction",
    response_model=DailyReportDraftOut,
    status_code=200,
    dependencies=[Depends(require_write_header)],
)
def create_my_report_correction(
    data: ReportCorrectionCreate,
    response: Response,
    revision_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = create_correction_service(
        db=db,
        revision_id=revision_id,
        data=data,
        current_user=current_user,
    )

    response.headers["Cache-Control"] = "no-store"

    return result