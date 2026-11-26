import logging

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from model import (
    AuditEvent,
    DailyReport,
    ReportContribution,
    ReportEntry,
    ReportEntryReview,
    ReportRequirement,
    ReportRevision,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# REMOVE MY DRAFT ENTRY
#
# Only the author can remove an entry.
# Only the latest unsubmitted revision can be changed.
#
# Protects entries with review decisions or links to senior
# reports. Keeps the report, revision, and removal audit.
#
# Lock order:
# employee -> requirement -> report -> revision -> entry
# ============================================================

def remove_my_draft_entry(
    db: Session,
    entry_id: int,
    current_user: User,
) -> None:
    if (
        not current_user.is_active
        or current_user.role != UserRole.employee
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "Only active employees can remove "
                "their own draft entries"
            ),
        )

    if entry_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Entry ID must be greater than zero",
        )

    try:
        # Check ownership before acquiring locks.
        info = db.execute(
            select(
                ReportRequirement.id.label("requirement_id"),
                DailyReport.id.label("report_id"),
                ReportRevision.id.label("revision_id"),
            )
            .select_from(ReportEntry)
            .join(
                ReportRevision,
                ReportRevision.id == ReportEntry.revision_id,
            )
            .join(
                DailyReport,
                DailyReport.id == ReportRevision.report_id,
            )
            .join(
                ReportRequirement,
                ReportRequirement.id == DailyReport.requirement_id,
            )
            .where(
                ReportEntry.id == entry_id,
                ReportRequirement.user_id == current_user.id,
            )
        ).first()

        if info is None:
            raise HTTPException(
                status_code=404,
                detail="Report entry not found",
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

        if report is None:
            raise HTTPException(
                status_code=404,
                detail="Report not found",
            )

        revision = db.scalar(
            select(ReportRevision)
            .where(ReportRevision.report_id == report.id)
            .order_by(ReportRevision.version_number.desc())
            .limit(1)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if (
            revision is None
            or revision.id != info.revision_id
            or revision.submitted_at is not None
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Only entries in the latest unsubmitted "
                    "revision can be removed"
                ),
            )

        entry = db.scalar(
            select(ReportEntry)
            .where(
                ReportEntry.id == entry_id,
                ReportEntry.revision_id == revision.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if entry is None:
            raise HTTPException(
                status_code=404,
                detail="Report entry not found",
            )

        # Do not delete an entry that already has a decision
        # or is referenced by a senior's report.
        review_id = db.scalar(
            select(ReportEntryReview.id)
            .where(ReportEntryReview.entry_id == entry.id)
            .limit(1)
        )

        contribution_id = db.scalar(
            select(ReportContribution.id)
            .where(
                ReportContribution.junior_entry_id == entry.id
            )
            .limit(1)
        )

        if review_id is not None or contribution_id is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "An entry with a review decision or "
                    "senior-report contribution cannot be removed"
                ),
            )

        # AuditEvent.record_id is a historical identifier,
        # so the audit remains after the draft entry is deleted.
        # Report text is deliberately excluded.
        db.add(
            AuditEvent(
                actor_id=employee.id,
                action="report_draft_entry_removed",
                record_type="report_entry",
                record_id=entry.id,
                change_summary={
                    "report_id": report.id,
                    "revision_id": revision.id,
                    "version_number": revision.version_number,
                    "task_id": entry.task_id,
                    "project_id": entry.project_id,
                    "reviewer_id": entry.reviewer_id,
                },
            )
        )

        db.delete(entry)
        db.flush()
        db.commit()

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed removing draft entry"
        )

        raise HTTPException(
            status_code=503,
            detail="Removing report entries is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None