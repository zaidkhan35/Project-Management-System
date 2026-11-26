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
from app.schemas.daily_reports import (
    DailyReportDraftCreate,
    DailyReportDraftOut,
    ReportEntryContentUpdate,
    ReportEntryInput,
    ReportEntryOut,
)
from app.services.daily_reports import (
    create_daily_report_draft as create_daily_report_draft_service,
    get_my_daily_report as get_my_daily_report_service,
    update_my_draft_entry as update_my_draft_entry_service,
)
from app.services.report_entries import (
    add_my_draft_entry as add_my_draft_entry_service,
)
from app.services.report_entry_removal import (
    remove_my_draft_entry as remove_my_draft_entry_service,
)


from database import get_db
from model import User


router = APIRouter(
    prefix="/daily-reports",
    tags=["Daily Reports"],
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
# CREATE A DAILY REPORT DRAFT
#
# Employee identity comes from the authenticated session.
# The service checks requirement ownership and eligibility.
# ============================================================

@router.post(
    "/requirements/{requirement_id}/draft",
    response_model=DailyReportDraftOut,
    status_code=201,
    dependencies=[Depends(require_write_header)],
)
def create_daily_report_draft(
    data: DailyReportDraftCreate,
    response: Response,
    requirement_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = create_daily_report_draft_service(
        db=db,
        requirement_id=requirement_id,
        data=data,
        current_user=current_user,
    )

    response.headers["Cache-Control"] = "no-store"

    return result

# ============================================================
# GET MY REPORT'S LATEST REVISION
# No write-request header is needed for this read operation.
# ============================================================

@router.get(
    "/requirements/{requirement_id}",
    response_model=DailyReportDraftOut,
)
def get_my_daily_report(
    response: Response,
    requirement_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = get_my_daily_report_service(
        db=db,
        requirement_id=requirement_id,
        current_user=current_user,
    )

    response.headers["Cache-Control"] = "no-store"

    return result




# ============================================================
# REPLACE A DRAFT ENTRY'S TEXT
# ============================================================

@router.put(
    "/entries/{entry_id}/content",
    response_model=ReportEntryOut,
    dependencies=[Depends(require_write_header)],
)
def update_my_draft_entry(
    data: ReportEntryContentUpdate,
    response: Response,
    entry_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = update_my_draft_entry_service(
        db=db,
        entry_id=entry_id,
        data=data,
        current_user=current_user,
    )

    response.headers["Cache-Control"] = "no-store"

    return result




# ============================================================
# ADD ONE ENTRY TO AN EXISTING DRAFT
# ============================================================

@router.post(
    "/revisions/{revision_id}/entries",
    response_model=ReportEntryOut,
    status_code=201,
    dependencies=[Depends(require_write_header)],
)
def add_my_draft_entry(
    data: ReportEntryInput,
    response: Response,
    revision_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = add_my_draft_entry_service(
        db=db,
        revision_id=revision_id,
        data=data,
        current_user=current_user,
    )

    response.headers["Cache-Control"] = "no-store"

    return result



# ============================================================
# REMOVE ONE DRAFT ENTRY
# Returns 204 with no response body.
# ============================================================

@router.delete(
    "/entries/{entry_id}",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(require_write_header)],
)
def remove_my_draft_entry(
    entry_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    remove_my_draft_entry_service(
        db=db,
        entry_id=entry_id,
        current_user=current_user,
    )

    return Response(
        status_code=204,
        headers={"Cache-Control": "no-store"},
    )