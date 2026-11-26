from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Path,
    Response,
)
from sqlalchemy.orm import Session

from app.dependencies import require_manager
from app.schemas.email_job_resolution import (
    EmailJobResolutionCreate,
    EmailJobResolutionOut,
)
from app.services.email_job_resolution import resolve_email_job
from database import get_db
from model import User


router = APIRouter(
    prefix="/email-jobs",
    tags=["Email Jobs"],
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
# MANAGER CLOSES AN UNCERTAIN DELIVERY
#
# The service permits:
# - Failed jobs with an uncertain delivery outcome.
# - Expired running jobs with explicit worker-stop confirmation.
#
# Never sends or requeues an email.
# ============================================================

@router.post(
    "/{job_id}/resolution",
    response_model=EmailJobResolutionOut,
    dependencies=[Depends(require_write_header)],
)
def resolve_email_job_endpoint(
    data: EmailJobResolutionCreate,
    response: Response,
    job_id: int = Path(gt=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = resolve_email_job(
        db=db,
        job_id=job_id,
        expected_attempt_number=data.expected_attempt_number,
        resolution_note=data.resolution_note,
        current_manager=current_manager,
        worker_stopped_confirmed=data.worker_stopped_confirmed,
    )

    response.headers["Cache-Control"] = "no-store"

    return result