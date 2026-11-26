import logging

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.report_reviews import ReportEntryReviewOut
from model import (
    DailyReport,
    ReportEntry,
    ReportEntryReview,
    ReportRequirement,
    ReportRevision,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# READ REVIEWS FOR MY SUBMITTED REVISION
#
# Only the report's author can use this operation.
# Older submitted revisions remain available for history.
#
# Returns saved decisions only.
# An empty list means no decisions have been recorded.
# ============================================================

def list_my_report_reviews(
    db: Session,
    revision_id: int,
    current_user: User,
) -> list[ReportEntryReviewOut]:

    if (
        not current_user.is_active
        or current_user.role != UserRole.employee
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active employees can read their own report reviews",
        )

    if revision_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Revision ID must be greater than zero",
        )

    try:
        # Check ownership before reading any review feedback.
        revision = db.execute(
            select(
                ReportRevision.id,
                ReportRevision.submitted_at,
            )
            .select_from(ReportRevision)
            .join(
                DailyReport,
                DailyReport.id == ReportRevision.report_id,
            )
            .join(
                ReportRequirement,
                ReportRequirement.id == DailyReport.requirement_id,
            )
            .where(
                ReportRevision.id == revision_id,
                ReportRequirement.user_id == current_user.id,
            )
        ).first()

        if revision is None:
            raise HTTPException(
                status_code=404,
                detail="Report revision not found",
            )

        if revision.submitted_at is None:
            raise HTTPException(
                status_code=409,
                detail="This revision has not been submitted for review",
            )

        reviews = db.scalars(
            select(ReportEntryReview)
            .join(
                ReportEntry,
                ReportEntry.id == ReportEntryReview.entry_id,
            )
            .where(ReportEntry.revision_id == revision_id)
            .order_by(
                ReportEntryReview.entry_id.asc(),
                ReportEntryReview.id.asc(),
            )
        ).all()

        return [
            ReportEntryReviewOut.model_validate(review)
            for review in reviews
        ]

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while reading report review results"
        )

        raise HTTPException(
            status_code=503,
            detail="Report review results are temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None