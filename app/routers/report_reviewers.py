"""Manager operations for report reviewer assignments."""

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

from app.dependencies import require_manager
from app.schemas.report_reviewers import (
    ReportEntryReviewerAssign,
    ReportEntryReviewerOut,
    ReportEntryReviewerPendingOut,
    ReportEntryReviewerReassign,
)
from app.services.report_reviewer_queue import (
    list_entries_waiting_for_reviewer,
)
from app.services.report_reviewer_reassignment import (
    reassign_submitted_entry_reviewer,
)
from app.services.report_reviewers import (
    assign_general_entry_reviewer as assign_reviewer_service,
)
from database import get_db
from model import User


router = APIRouter(
    prefix="/daily-reports",
    tags=["Report Reviewers"],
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


# ============================================================
# ASSIGN A GENERAL DRAFT ENTRY'S REVIEWER
# Existing behavior remains unchanged.
# ============================================================

@router.put(
    "/entries/{entry_id}/reviewer",
    response_model=ReportEntryReviewerOut,
    dependencies=[Depends(require_write_header)],
)
def assign_general_entry_reviewer(
    data: ReportEntryReviewerAssign,
    response: Response,
    entry_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = assign_reviewer_service(
        db=db,
        entry_id=entry_id,
        data=data,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"
    return result


# ============================================================
# REASSIGN A SUBMITTED, UNREVIEWED ENTRY
# Supports task, project-general, and office-general entries.
# ============================================================

@router.post(
    "/entries/{entry_id}/reviewer/reassign",
    response_model=ReportEntryReviewerOut,
    dependencies=[Depends(require_write_header)],
)
def reassign_report_entry_reviewer(
    data: ReportEntryReviewerReassign,
    response: Response,
    entry_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = reassign_submitted_entry_reviewer(
        db=db,
        entry_id=entry_id,
        data=data,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"
    return result


# ============================================================
# LIST ENTRIES WAITING FOR INITIAL REVIEWER ASSIGNMENT
# Existing queue behavior remains unchanged.
# ============================================================

@router.get(
    "/reviewer-assignments/pending",
    response_model=list[ReportEntryReviewerPendingOut],
)
def list_pending_reviewer_assignments(
    response: Response,
    employee_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = list_entries_waiting_for_reviewer(
        db=db,
        current_manager=current_manager,
        employee_id=employee_id,
        limit=limit,
        offset=offset,
    )

    response.headers["Cache-Control"] = "no-store"
    return result