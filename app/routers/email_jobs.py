from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.dependencies import require_manager
from app.schemas.email_jobs import EmailJobSummaryOut
from app.services.email_job_monitoring import list_email_jobs
from database import get_db
from model import JobStatus, User


router = APIRouter(
    prefix="/email-jobs",
    tags=["Email Job Monitoring"],
)


# ============================================================
# MANAGER VIEWS REMINDER EMAIL JOBS
#
# Read-only: this endpoint does not retry or change jobs.
# No write-request header is required.
# ============================================================

@router.get(
    "",
    response_model=list[EmailJobSummaryOut],
)
def get_email_jobs(
    response: Response,
    job_status: JobStatus | None = Query(default=None),
    needs_investigation: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
):
    result = list_email_jobs(
        db=db,
        current_manager=current_manager,
        job_status=job_status,
        needs_investigation=needs_investigation,
        limit=limit,
        offset=offset,
    )

    response.headers["Cache-Control"] = "no-store"

    return result