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

from app.dependencies import get_current_user
from app.schemas.report_reviews import (
    ReportEntryPendingReviewOut,
    ReportEntryReviewCreate,
    ReportEntryReviewOut,
)
from app.services.report_review_queue import list_my_pending_reviews
from app.services.report_reviews import (
    review_report_entry as review_entry_service,
)
from app.services.report_review_results import list_my_report_reviews
from database import get_db
from model import User


router = APIRouter(
    prefix="/daily-reports",
    tags=["Report Reviews"],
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
# SENIOR'S PENDING REVIEW QUEUE
# Read-only: no write-request header is required.
# ============================================================

@router.get(
    "/reviews/pending",
    response_model=list[ReportEntryPendingReviewOut],
)
def get_my_pending_reviews(
    response: Response,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = list_my_pending_reviews(
        db=db,
        current_user=current_user,
        limit=limit,
        offset=offset,
    )

    response.headers["Cache-Control"] = "no-store"

    return result


# ============================================================
# APPROVE AN ENTRY OR REQUEST CHANGES
#
# The service checks:
# - Assigned senior and reviewer eligibility.
# - Latest submitted junior revision.
# - Existing review decisions.
#
# Repeated identical requests return the saved review.
# ============================================================

@router.post(
    "/entries/{entry_id}/review",
    response_model=ReportEntryReviewOut,
    status_code=200,
    dependencies=[Depends(require_write_header)],
)
def review_report_entry(
    data: ReportEntryReviewCreate,
    response: Response,
    entry_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = review_entry_service(
        db=db,
        entry_id=entry_id,
        data=data,
        current_user=current_user,
    )

    response.headers["Cache-Control"] = "no-store"

    return result



# ============================================================
# EMPLOYEE READS THEIR REPORT'S REVIEW RESULTS
# Read-only: no write-request header is required.
# ============================================================

@router.get(
    "/revisions/{revision_id}/reviews",
    response_model=list[ReportEntryReviewOut],
)
def get_my_report_reviews(
    response: Response,
    revision_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = list_my_report_reviews(
        db=db,
        revision_id=revision_id,
        current_user=current_user,
    )

    response.headers["Cache-Control"] = "no-store"

    return result