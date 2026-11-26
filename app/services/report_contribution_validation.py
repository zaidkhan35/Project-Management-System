from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from model import (
    DailyReport,
    ReportContribution,
    ReportEntry,
    ReportEntryReview,
    ReportRequirement,
    ReportRevision,
    ReportType,
    ReviewDecision,
)


# ============================================================
# CONTRIBUTION SNAPSHOT
#
# Each tuple contains:
# contribution ID, junior entry ID, junior author ID.
#
# Submission uses this to:
# - Lock all involved employees in a consistent order.
# - Detect links changed while acquiring those locks.
# ============================================================

def get_contribution_snapshot(
    db: Session,
    senior_revision_id: int,
) -> list[tuple[int, int, int]]:
    rows = db.execute(
        select(
            ReportContribution.id,
            ReportContribution.junior_entry_id,
            ReportRequirement.user_id,
        )
        .select_from(ReportContribution)
        .join(
            ReportEntry,
            ReportEntry.id == ReportContribution.junior_entry_id,
        )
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
            ReportContribution.senior_revision_id
            == senior_revision_id
        )
        .order_by(ReportContribution.id)
    ).all()

    return [
        (row[0], row[1], row[2])
        for row in rows
    ]


# ============================================================
# VALIDATE CONTRIBUTIONS BEFORE SUBMISSION
#
# Internal helper: the caller must already hold the employee
# locks identified by the snapshot and the senior report locks.
#
# Does not commit or change records.
# Returns the number of validated contribution links.
# ============================================================

def validate_submission_contributions(
    db: Session,
    senior_revision_id: int,
    senior_user_id: int,
    report_type: ReportType,
    requirement: ReportRequirement,
    expected_snapshot: list[tuple[int, int, int]],
) -> int:
    current_snapshot = get_contribution_snapshot(
        db=db,
        senior_revision_id=senior_revision_id,
    )

    if current_snapshot != expected_snapshot:
        raise HTTPException(
            status_code=409,
            detail="Contributions changed; reload and submit again",
        )

    if not current_snapshot:
        return 0

    if report_type != ReportType.senior_report:
        raise HTTPException(
            status_code=409,
            detail="Only senior reports can contain junior contributions",
        )

    rows = db.execute(
        select(
            ReportEntry.id.label("entry_id"),
            ReportEntry.reviewer_id.label("assigned_reviewer_id"),
            ReportRevision.report_id.label("junior_report_id"),
            ReportRevision.version_number,
            ReportRevision.submitted_at,
            DailyReport.report_type.label("junior_report_type"),
            ReportRequirement.user_id.label("author_id"),
            ReportRequirement.work_date,
            ReportEntryReview.reviewer_id.label("actual_reviewer_id"),
            ReportEntryReview.decision,
        )
        .select_from(ReportContribution)
        .join(
            ReportEntry,
            ReportEntry.id == ReportContribution.junior_entry_id,
        )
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
        .outerjoin(
            ReportEntryReview,
            ReportEntryReview.entry_id == ReportEntry.id,
        )
        .where(
            ReportContribution.senior_revision_id
            == senior_revision_id
        )
        .order_by(ReportContribution.id)
    ).all()

    if len(rows) != len(current_snapshot):
        raise HTTPException(
            status_code=409,
            detail="A contribution is unavailable; reload the report",
        )

    junior_report_ids = {
        row.junior_report_id
        for row in rows
    }

    latest_versions = dict(
        db.execute(
            select(
                ReportRevision.report_id,
                func.max(ReportRevision.version_number),
            )
            .where(
                ReportRevision.report_id.in_(junior_report_ids)
            )
            .group_by(ReportRevision.report_id)
        ).all()
    )

    for row in rows:
        if (
            row.junior_report_type != ReportType.junior_update
            or row.author_id == senior_user_id
            or row.submitted_at is None
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Contribution entry {row.entry_id} must belong "
                    "to another employee's submitted junior report"
                ),
            )

        if row.work_date != requirement.work_date:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Contribution entry {row.entry_id} has a "
                    "different reporting date"
                ),
            )

        if (
            row.assigned_reviewer_id != senior_user_id
            or row.actual_reviewer_id != senior_user_id
            or row.decision != ReviewDecision.approved
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Contribution entry {row.entry_id} must "
                    "have been approved by you"
                ),
            )

        if (
            latest_versions.get(row.junior_report_id)
            != row.version_number
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Contribution entry {row.entry_id} belongs to an "
                    "older revision. Remove its link and include the "
                    "corrected entry after approving it."
                ),
            )

    return len(rows)