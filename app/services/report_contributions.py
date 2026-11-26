import logging

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.report_contributions import (
    ReportContributionCreate,
    ReportContributionOut,
)
from model import (
    AuditEvent,
    DailyReport,
    ReportContribution,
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
# ADD AN APPROVED JUNIOR CONTRIBUTION
#
# The senior must:
# - Own the latest, unsubmitted senior revision.
# - Be the assigned reviewer who approved the junior entry.
#
# Both reports must represent the same working date.
# The junior entry must belong to its latest submitted revision.
#
# No report text, review decisions, or task ownership changes.
# ============================================================

def add_report_contribution(
    db: Session,
    senior_revision_id: int,
    data: ReportContributionCreate,
    current_user: User,
) -> ReportContributionOut:

    if (
        not current_user.is_active
        or current_user.role != UserRole.employee
        or current_user.seniority != Seniority.senior
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active senior employees can add contributions",
        )

    if senior_revision_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Revision ID must be greater than zero",
        )

    try:
        # ----------------------------------------------------
        # Locate the senior's own report.
        # ----------------------------------------------------

        senior_info = db.execute(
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
                ReportRevision.id == senior_revision_id,
                ReportRequirement.user_id == current_user.id,
            )
        ).first()

        if senior_info is None:
            raise HTTPException(
                status_code=404,
                detail="Your senior report revision was not found",
            )

        # Only inspect junior entries assigned to this senior.
        junior_info = db.execute(
            select(
                ReportEntry.revision_id,
                ReportRevision.report_id,
                ReportRequirement.id.label("requirement_id"),
                ReportRequirement.user_id.label("author_id"),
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
                ReportEntry.id == data.junior_entry_id,
                ReportEntry.reviewer_id == current_user.id,
            )
        ).first()

        if junior_info is None:
            raise HTTPException(
                status_code=404,
                detail="Assigned junior entry not found",
            )

        if junior_info.author_id == current_user.id:
            raise HTTPException(
                status_code=409,
                detail="You cannot add your own entry as a junior contribution",
            )

        # ----------------------------------------------------
        # Lock shared records in a consistent order.
        #
        # users -> requirements -> reports -> revisions
        # -> entry -> review.
        # ----------------------------------------------------

        user_ids = sorted({
            current_user.id,
            junior_info.author_id,
        })

        locked_users = db.scalars(
            select(User)
            .where(User.id.in_(user_ids))
            .order_by(User.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        users = {user.id: user for user in locked_users}
        senior = users.get(current_user.id)

        if (
            senior is None
            or not senior.is_active
            or senior.role != UserRole.employee
            or senior.seniority != Seniority.senior
        ):
            raise HTTPException(
                status_code=403,
                detail="Your account is not eligible to add contributions",
            )

        requirement_ids = sorted({
            senior_info.requirement_id,
            junior_info.requirement_id,
        })

        locked_requirements = db.scalars(
            select(ReportRequirement)
            .where(ReportRequirement.id.in_(requirement_ids))
            .order_by(ReportRequirement.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        requirements = {
            requirement.id: requirement
            for requirement in locked_requirements
        }

        senior_requirement = requirements.get(
            senior_info.requirement_id
        )
        junior_requirement = requirements.get(
            junior_info.requirement_id
        )

        if (
            senior_requirement is None
            or junior_requirement is None
            or senior_requirement.user_id != senior.id
            or junior_requirement.user_id != junior_info.author_id
        ):
            raise HTTPException(
                status_code=409,
                detail="Report ownership changed; reload and retry",
            )

        report_ids = sorted({
            senior_info.report_id,
            junior_info.report_id,
        })

        locked_reports = db.scalars(
            select(DailyReport)
            .where(DailyReport.id.in_(report_ids))
            .order_by(DailyReport.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        reports = {report.id: report for report in locked_reports}

        senior_report = reports.get(senior_info.report_id)
        junior_report = reports.get(junior_info.report_id)

        if (
            senior_report is None
            or junior_report is None
            or senior_report.requirement_id != senior_requirement.id
            or junior_report.requirement_id != junior_requirement.id
            or senior_report.report_type != ReportType.senior_report
            or junior_report.report_type != ReportType.junior_update
        ):
            raise HTTPException(
                status_code=409,
                detail="A contribution requires a senior report and a junior report",
            )

        # Lock each report's latest revision in report-ID order.
        latest_revisions = {}

        for report_id in report_ids:
            latest_revisions[report_id] = db.scalar(
                select(ReportRevision)
                .where(ReportRevision.report_id == report_id)
                .order_by(ReportRevision.version_number.desc())
                .limit(1)
                .with_for_update()
                .execution_options(populate_existing=True)
            )

        senior_revision = latest_revisions[senior_report.id]
        junior_revision = latest_revisions[junior_report.id]

        if (
            senior_revision is None
            or senior_revision.id != senior_revision_id
            or senior_revision.submitted_at is not None
        ):
            raise HTTPException(
                status_code=409,
                detail="Contributions can only be added to your latest draft",
            )

        # Return an existing link without duplicating it.
        # Historical links are not rewritten when a junior
        # later creates another revision.
        existing = db.scalar(
            select(ReportContribution)
            .where(
                ReportContribution.senior_revision_id
                == senior_revision.id,
                ReportContribution.junior_entry_id
                == data.junior_entry_id,
            )
        )

        if existing is not None:
            result = ReportContributionOut.model_validate(existing)
            db.commit()
            return result

        if (
            junior_revision is None
            or junior_revision.id != junior_info.revision_id
            or junior_revision.submitted_at is None
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "New contributions must reference the junior's "
                    "latest submitted revision"
                ),
            )

        if senior_requirement.work_date != junior_requirement.work_date:
            raise HTTPException(
                status_code=409,
                detail="Both reports must have the same reporting date",
            )

        junior_entry = db.scalar(
            select(ReportEntry)
            .where(
                ReportEntry.id == data.junior_entry_id,
                ReportEntry.revision_id == junior_revision.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if (
            junior_entry is None
            or junior_entry.reviewer_id != senior.id
        ):
            raise HTTPException(
                status_code=404,
                detail="Assigned junior entry not found",
            )

        review = db.scalar(
            select(ReportEntryReview)
            .where(
                ReportEntryReview.entry_id == junior_entry.id
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if (
            review is None
            or review.decision != ReviewDecision.approved
            or review.reviewer_id != senior.id
        ):
            raise HTTPException(
                status_code=409,
                detail="You must approve this junior entry before including it",
            )

        # ----------------------------------------------------
        # Save the reference and its audit event together.
        # ----------------------------------------------------

        contribution = ReportContribution(
            senior_revision_id=senior_revision.id,
            junior_entry_id=junior_entry.id,
        )

        db.add(contribution)
        db.flush()

        db.add(
            AuditEvent(
                actor_id=senior.id,
                action="report_contribution_added",
                record_type="report_contribution",
                record_id=contribution.id,
                change_summary={
                    "senior_revision_id": senior_revision.id,
                    "junior_revision_id": junior_revision.id,
                    "junior_entry_id": junior_entry.id,
                    "review_id": review.id,
                },
            )
        )

        result = ReportContributionOut.model_validate(contribution)

        db.flush()
        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while adding a report contribution"
        )

        raise HTTPException(
            status_code=503,
            detail="Adding report contributions is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None


# ============================================================
# LIST CONTRIBUTIONS IN MY SENIOR REPORT REVISION
#
# Only the report's owner can use this operation.
# Submitted revisions remain readable for history.
# ============================================================

def list_my_report_contributions(
    db: Session,
    senior_revision_id: int,
    current_user: User,
    limit: int = 20,
    offset: int = 0,
) -> list[ReportContributionOut]:

    if (
        not current_user.is_active
        or current_user.role != UserRole.employee
        or current_user.seniority != Seniority.senior
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active senior employees can list their contributions",
        )

    if senior_revision_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Revision ID must be greater than zero",
        )

    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="Limit must be 1 to 100 and offset cannot be negative",
        )

    try:
        # Confirm ownership before reading contribution links.
        owned_revision_id = db.scalar(
            select(ReportRevision.id)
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
                ReportRevision.id == senior_revision_id,
                ReportRequirement.user_id == current_user.id,
                DailyReport.report_type == ReportType.senior_report,
            )
        )

        if owned_revision_id is None:
            raise HTTPException(
                status_code=404,
                detail="Your senior report revision was not found",
            )

        contributions = db.scalars(
            select(ReportContribution)
            .where(
                ReportContribution.senior_revision_id
                == owned_revision_id
            )
            .order_by(ReportContribution.id)
            .limit(limit)
            .offset(offset)
        ).all()

        return [
            ReportContributionOut.model_validate(contribution)
            for contribution in contributions
        ]

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while listing report contributions"
        )

        raise HTTPException(
            status_code=503,
            detail="Report contributions are temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

# ============================================================
# REMOVE A CONTRIBUTION FROM MY LATEST DRAFT
#
# Removes only the contribution link.
# Submitted revisions and junior entries remain unchanged.
# ============================================================

def remove_my_report_contribution(
    db: Session,
    contribution_id: int,
    current_user: User,
) -> None:

    if (
        not current_user.is_active
        or current_user.role != UserRole.employee
        or current_user.seniority != Seniority.senior
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active senior employees can remove contributions",
        )

    if contribution_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Contribution ID must be greater than zero",
        )

    try:
        # Find the link through the authenticated report owner.
        info = db.execute(
            select(
                ReportContribution.senior_revision_id,
                ReportRevision.report_id,
                ReportRequirement.id.label("requirement_id"),
            )
            .select_from(ReportContribution)
            .join(
                ReportRevision,
                ReportRevision.id
                == ReportContribution.senior_revision_id,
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
                ReportContribution.id == contribution_id,
                ReportRequirement.user_id == current_user.id,
            )
        ).first()

        if info is None:
            raise HTTPException(
                status_code=404,
                detail="Contribution not found",
            )

        # Lock order matches the other report write operations:
        # user -> requirement -> report -> revision -> link.
        senior = db.scalar(
            select(User)
            .where(User.id == current_user.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if (
            senior is None
            or not senior.is_active
            or senior.role != UserRole.employee
            or senior.seniority != Seniority.senior
        ):
            raise HTTPException(
                status_code=403,
                detail="Your account is not eligible to remove contributions",
            )

        requirement = db.scalar(
            select(ReportRequirement)
            .where(
                ReportRequirement.id == info.requirement_id,
                ReportRequirement.user_id == senior.id,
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
            or report.report_type != ReportType.senior_report
        ):
            raise HTTPException(
                status_code=409,
                detail="This operation requires a senior report",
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
            or revision.id != info.senior_revision_id
            or revision.submitted_at is not None
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Contributions can only be removed "
                    "from your latest unsubmitted revision"
                ),
            )

        contribution = db.scalar(
            select(ReportContribution)
            .where(
                ReportContribution.id == contribution_id,
                ReportContribution.senior_revision_id == revision.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if contribution is None:
            raise HTTPException(
                status_code=404,
                detail="Contribution not found",
            )

        # Preserve the removed link's identifying information.
        # Audit record_id is a historical ID, not a foreign key.
        db.add(
            AuditEvent(
                actor_id=senior.id,
                action="report_contribution_removed",
                record_type="report_contribution",
                record_id=contribution.id,
                change_summary={
                    "report_id": report.id,
                    "senior_revision_id": revision.id,
                    "junior_entry_id": contribution.junior_entry_id,
                },
            )
        )

        db.delete(contribution)
        db.flush()
        db.commit()

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while removing a report contribution"
        )

        raise HTTPException(
            status_code=503,
            detail="Removing report contributions is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None