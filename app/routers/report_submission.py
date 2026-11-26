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
from app.schemas.report_submission import DailyReportSubmissionOut
from app.services.report_submission import (
    submit_my_daily_report as submit_report_service,
)
from database import get_db
from model import User


router = APIRouter(
    prefix="/daily-reports",
    tags=["Report Submission"],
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
# SUBMIT MY DAILY REPORT
#
# No request body is needed.
# The service reads the saved entries and records the time.
# Junior submission sends entries for review, not approval.
# ============================================================

@router.post(
    "/revisions/{revision_id}/submit",
    response_model=DailyReportSubmissionOut,
    dependencies=[Depends(require_write_header)],
)
def submit_my_daily_report(
    response: Response,
    revision_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = submit_report_service(
        db=db,
        revision_id=revision_id,
        current_user=current_user,
    )

    response.headers["Cache-Control"] = "no-store"

    return result