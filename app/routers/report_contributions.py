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
from app.schemas.report_contributions import (
    ReportContributionCreate,
    ReportContributionOut,
)
from app.services.report_contributions import (
    add_report_contribution,
    list_my_report_contributions,
    remove_my_report_contribution,
)
from database import get_db
from model import User


router = APIRouter(
    prefix="/daily-reports",
    tags=["Report Contributions"],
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
# ADD AN APPROVED JUNIOR ENTRY TO MY SENIOR DRAFT
#
# Returns 200 for both a new link and an existing identical link.
# The service checks ownership, approval, and reporting dates.
# ============================================================

@router.post(
    "/revisions/{revision_id}/contributions",
    response_model=ReportContributionOut,
    status_code=200,
    dependencies=[Depends(require_write_header)],
)
def add_my_report_contribution(
    data: ReportContributionCreate,
    response: Response,
    revision_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = add_report_contribution(
        db=db,
        senior_revision_id=revision_id,
        data=data,
        current_user=current_user,
    )

    response.headers["Cache-Control"] = "no-store"

    return result

# ============================================================
# LIST CONTRIBUTIONS IN MY SENIOR REVISION
# Read-only: no write-request header is required.
# ============================================================

@router.get(
    "/revisions/{revision_id}/contributions",
    response_model=list[ReportContributionOut],
)
def get_my_report_contributions(
    response: Response,
    revision_id: int = Path(gt=0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = list_my_report_contributions(
        db=db,
        senior_revision_id=revision_id,
        current_user=current_user,
        limit=limit,
        offset=offset,
    )

    response.headers["Cache-Control"] = "no-store"

    return result


# ============================================================
# REMOVE A CONTRIBUTION LINK FROM MY DRAFT
# Successful deletion returns 204 with no response body.
# ============================================================

@router.delete(
    "/contributions/{contribution_id}",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(require_write_header)],
)
def delete_my_report_contribution(
    contribution_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    remove_my_report_contribution(
        db=db,
        contribution_id=contribution_id,
        current_user=current_user,
    )

    return Response(
        status_code=204,
        headers={"Cache-Control": "no-store"},
    )