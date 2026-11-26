import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.daily_reports import (
    DailyReportDraftOut,
    ReportEntryOut,
    ReportRevisionOut,
)
from app.schemas.report_corrections import ReportCorrectionCreate
from model import (
    AuditEvent,
    DailyReport,
    ReportEntry,
    ReportEntryReview,
    ReportRequirement,
    ReportRevision,
    ReportType,
    ReviewDecision,
    Seniority,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# BUILD THE CORRECTION DRAFT RESPONSE
# ============================================================

def _draft_output(
    db: Session,
    report: DailyReport,
    revision: ReportRevision,
) -> DailyReportDraftOut:
    entries = db.scalars(
        select(ReportEntry)
        .where(ReportEntry.revision_id == revision.id)
        .order_by(ReportEntry.id)
    ).all()

    return DailyReportDraftOut(
        id=report.id,
        requirement_id=report.requirement_id,
        report_type=report.report_type,
        revision=ReportRevisionOut(
            id=revision.id,
            report_id=report.id,
            version_number=revision.version_number,
            created_at=revision.created_at,
            submitted_at=revision.submitted_at,
            entries=[
                ReportEntryOut.model_validate(entry)
                for entry in entries
            ],
        ),
    )


# ============================================================
# CREATE MY CORRECTION DRAFT
#
# revision_id identifies the submitted revision being corrected.
#
# Lock order:
# employee -> requirement -> report -> revisions -> entries.
#
# Original entries and reviews are never modified.
# ============================================================

def create_my_report_correction(
    db: Session,
    revision_id: int,
    data: ReportCorrectionCreate,
    current_user: User,
) -> DailyReportDraftOut:

    if (
        not current_user.is_active
        or current_user.role != UserRole.employee
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active employees can correct their own reports",
        )

    if revision_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Revision ID must be greater than zero",
        )

    try:
        # Check ownership without exposing another user's report.
        info = db.execute(
            select(
                ReportRevision.report_id,
                ReportRequirement.id.label("requirement_id"),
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

        if info is None:
            raise HTTPException(
                status_code=404,
                detail="Report revision not found",
            )

        employee = db.scalar(
            select(User)
            .where(User.id == current_user.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if (
            employee is None
            or not employee.is_active
            or employee.role != UserRole.employee
        ):
            raise HTTPException(
                status_code=403,
                detail="Your employee account is unavailable",
            )

        if employee.seniority != Seniority.junior:
            raise HTTPException(
                status_code=409,
                detail="This correction workflow is for junior reports",
            )

        requirement = db.scalar(
            select(ReportRequirement)
            .where(
                ReportRequirement.id == info.requirement_id,
                ReportRequirement.user_id == employee.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if requirement is None:
            raise HTTPException(
                status_code=404,
                detail="Reporting requirement not found",
            )

        report = db.scalar(
            select(DailyReport)
            .where(
                DailyReport.id == info.report_id,
                DailyReport.requirement_id == requirement.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if (
            report is None
            or report.report_type != ReportType.junior_update
        ):
            raise HTTPException(
                status_code=409,
                detail="This correction workflow requires a junior report",
            )

        latest = db.scalar(
            select(ReportRevision)
            .where(ReportRevision.report_id == report.id)
            .order_by(ReportRevision.version_number.desc())
            .limit(1)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        source = db.scalar(
            select(ReportRevision)
            .where(
                ReportRevision.id == revision_id,
                ReportRevision.report_id == report.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if source is None or source.submitted_at is None:
            raise HTTPException(
                status_code=409,
                detail="Select a submitted revision to correct",
            )

        if latest is None:
            raise HTTPException(
                status_code=409,
                detail="The report has no revision",
            )

        # ----------------------------------------------------
        # A repeated request returns the existing next draft.
        # It must not overwrite edits or the reopening reason.
        # ----------------------------------------------------

        if latest.id != source.id:
            if (
                latest.submitted_at is None
                and latest.version_number == source.version_number + 1
                and latest.reopened_by == employee.id
                and latest.reopen_reason
            ):
                result = _draft_output(db, report, latest)
                db.commit()
                return result

            raise HTTPException(
                status_code=409,
                detail="A newer revision exists; open the latest report",
            )

        # ----------------------------------------------------
        # At least one saved review must request changes.
        # ----------------------------------------------------

        requested_change = db.scalar(
            select(ReportEntryReview.id)
            .join(
                ReportEntry,
                ReportEntry.id == ReportEntryReview.entry_id,
            )
            .where(
                ReportEntry.revision_id == source.id,
                ReportEntryReview.decision
                == ReviewDecision.changes_requested,
            )
            .limit(1)
        )

        if requested_change is None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "A senior must request changes before "
                    "creating a correction"
                ),
            )

        source_entries = db.scalars(
            select(ReportEntry)
            .where(ReportEntry.revision_id == source.id)
            .order_by(ReportEntry.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        if not 1 <= len(source_entries) <= 30:
            raise HTTPException(
                status_code=409,
                detail="The submitted revision must contain 1 to 30 entries",
            )

        # ----------------------------------------------------
        # Create the next revision under the SAME daily report.
        # The original requirement and deadline stay unchanged.
        # ----------------------------------------------------

        correction = ReportRevision(
            report_id=report.id,
            version_number=source.version_number + 1,
            created_at=datetime.now(timezone.utc),
            submitted_at=None,
            reopened_by=employee.id,
            reopen_reason=data.reopen_reason,
        )

        db.add(correction)
        db.flush()

        # Copy values into NEW entries.
        # Do not copy entry IDs, reviews, or contribution links.
        for entry in source_entries:
            db.add(
                ReportEntry(
                    revision_id=correction.id,
                    task_id=entry.task_id,
                    project_id=entry.project_id,
                    completed_work=entry.completed_work,
                    remaining_work=entry.remaining_work,
                    blocker_note=entry.blocker_note,
                    reviewer_id=entry.reviewer_id,
                )
            )

        db.add(
            AuditEvent(
                actor_id=employee.id,
                action="report_correction_created",
                record_type="report_revision",
                record_id=correction.id,
                change_summary={
                    "report_id": report.id,
                    "source_revision_id": source.id,
                    "new_revision_id": correction.id,
                    "version_number": correction.version_number,
                    "entry_count": len(source_entries),
                },
            )
        )

        db.flush()

        result = _draft_output(db, report, correction)

        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while creating a report correction"
        )

        raise HTTPException(
            status_code=503,
            detail="Report corrections are temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None