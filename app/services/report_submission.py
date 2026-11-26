import logging
from datetime import datetime, timezone
from math import ceil
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.report_submission import DailyReportSubmissionOut
from app.services.daily_reports import _lock_entry_targets
from app.services.report_contribution_validation import (
    get_contribution_snapshot,
    validate_submission_contributions,
)
from config import settings
from model import (
    AuditEvent,
    DailyReport,
    LeaveRequest,
    LeaveStatus,
    OfficeHoliday,
    ProjectMembership,
    ReportEntry,
    ReportEntryReview,
    ReportRequirement,
    ReportRevision,
    ReportType,
    RequirementState,
    Seniority,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# BUILD SUBMISSION RESPONSE
# Never replaces an existing submission timestamp.
# ============================================================

def _submission_output(
    report: DailyReport,
    requirement: ReportRequirement,
    revision: ReportRevision,
) -> DailyReportSubmissionOut:
    if revision.submitted_at is None:
        raise ValueError("The revision has not been submitted")

    delay = (
        revision.submitted_at - requirement.due_at
    ).total_seconds()

    return DailyReportSubmissionOut(
        report_id=report.id,
        requirement_id=requirement.id,
        revision_id=revision.id,
        version_number=revision.version_number,
        report_type=report.report_type,
        submitted_at=revision.submitted_at,
        due_at=requirement.due_at,
        is_late=delay > 0,
        delay_seconds=max(0, ceil(delay)),
    )


# ============================================================
# ENTRY TARGET SNAPSHOT
#
# Detects entries added, removed, or assigned a different
# reviewer while submission is acquiring its locks.
# Text is read again after locking.
# ============================================================

def _entry_signature(entries) -> list[tuple]:
    return sorted(
        (
            entry.id,
            entry.task_id,
            entry.project_id,
            entry.reviewer_id,
        )
        for entry in entries
    )


# ============================================================
# SUBMIT MY DAILY REPORT
#
# Lock order:
# projects -> tasks -> users -> requirement -> report
# -> latest revision -> entries.
#
# User locks include the report author, assigned reviewers,
# and authors of linked junior contributions.
#
# All changes and the audit event commit together.
# ============================================================

def submit_my_daily_report(
    db: Session,
    revision_id: int,
    current_user: User,
) -> DailyReportSubmissionOut:

    if (
        not current_user.is_active
        or current_user.role != UserRole.employee
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active employees can submit their own reports",
        )

    if revision_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Revision ID must be greater than zero",
        )

    try:
        # ----------------------------------------------------
        # Locate the revision through its owner.
        # Another employee's revision is not exposed.
        # ----------------------------------------------------

        found = db.execute(
            select(
                ReportRevision,
                DailyReport,
                ReportRequirement,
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
            .execution_options(populate_existing=True)
        ).first()

        if found is None:
            raise HTTPException(
                status_code=404,
                detail="Report revision not found",
            )

        initial_revision, initial_report, initial_requirement = found

        # A retry returns the saved submission.
        # It does not submit again or create another audit event.
        if initial_revision.submitted_at is not None:
            return _submission_output(
                initial_report,
                initial_requirement,
                initial_revision,
            )

        # Capture contribution links before acquiring user locks.
        initial_contributions = get_contribution_snapshot(
            db=db,
            senior_revision_id=revision_id,
        )

        initial_entries = db.execute(
            select(
                ReportEntry.id,
                ReportEntry.task_id,
                ReportEntry.project_id,
                ReportEntry.reviewer_id,
            )
            .where(ReportEntry.revision_id == revision_id)
            .order_by(ReportEntry.id)
        ).all()

        if not initial_entries:
            raise HTTPException(
                status_code=409,
                detail="Add at least one entry before submitting",
            )

        initial_signature = _entry_signature(initial_entries)

        # This existing helper reads only task_id and project_id
        # from each entry. No draft text is needed here.
        tasks, main_tasks, _ = _lock_entry_targets(
            db=db,
            data=SimpleNamespace(entries=initial_entries),
            work_date=initial_requirement.work_date,
        )

        reviewer_ids = {
            entry.reviewer_id
            for entry in initial_entries
            if entry.reviewer_id is not None
        }

        contribution_author_ids = {
            author_id
            for _, _, author_id in initial_contributions
        }

        # Lock all involved users in ascending ID order.
        user_ids = sorted(
            {current_user.id}
            | reviewer_ids
            | contribution_author_ids
        )

        locked_users = db.scalars(
            select(User)
            .where(User.id.in_(user_ids))
            .order_by(User.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        users = {user.id: user for user in locked_users}
        employee = users.get(current_user.id)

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
                ReportRequirement.id == initial_requirement.id,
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
                DailyReport.id == initial_report.id,
                DailyReport.requirement_id == requirement.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if report is None:
            raise HTTPException(
                status_code=404,
                detail="Daily report not found",
            )

        revision = db.scalar(
            select(ReportRevision)
            .where(ReportRevision.report_id == report.id)
            .order_by(ReportRevision.version_number.desc())
            .limit(1)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if revision is None or revision.id != revision_id:
            raise HTTPException(
                status_code=409,
                detail="Only the latest revision can be submitted",
            )

        # Another request may have submitted while we waited.
        if revision.submitted_at is not None:
            result = _submission_output(
                report,
                requirement,
                revision,
            )
            db.commit()
            return result

        entries = db.scalars(
            select(ReportEntry)
            .where(ReportEntry.revision_id == revision.id)
            .order_by(ReportEntry.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        if _entry_signature(entries) != initial_signature:
            raise HTTPException(
                status_code=409,
                detail="Draft entries changed; reload and submit again",
            )

        if not 1 <= len(entries) <= 30:
            raise HTTPException(
                status_code=409,
                detail="A report must contain between 1 and 30 entries",
            )

        # ----------------------------------------------------
        # Check eligibility for the report's WORK DATE.
        # A late submission may happen on another day.
        # ----------------------------------------------------

        now = datetime.now(timezone.utc)
        office_today = now.astimezone(
            ZoneInfo(settings.app_timezone)
        ).date()

        if requirement.work_date > office_today:
            raise HTTPException(
                status_code=409,
                detail="A future report cannot be submitted",
            )

        holiday_id = db.scalar(
            select(OfficeHoliday.id)
            .where(
                OfficeHoliday.holiday_date == requirement.work_date
            )
            .limit(1)
        )

        leave_id = db.scalar(
            select(LeaveRequest.id)
            .where(
                LeaveRequest.user_id == employee.id,
                LeaveRequest.status == LeaveStatus.approved,
                LeaveRequest.start_date <= requirement.work_date,
                LeaveRequest.end_date >= requirement.work_date,
            )
            .limit(1)
        )

        if (
            requirement.work_date.weekday() >= 5
            or holiday_id is not None
            or leave_id is not None
            or requirement.requirement_state != RequirementState.required
        ):
            raise HTTPException(
                status_code=409,
                detail="Reporting is exempt for this work date",
            )

        expected_type = {
            Seniority.junior: ReportType.junior_update,
            Seniority.senior: ReportType.senior_report,
        }.get(employee.seniority)

        if expected_type is None or report.report_type != expected_type:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Your seniority no longer matches this draft; "
                    "ask your manager to resolve it"
                ),
            )

        # Drafts should never already have review decisions.
        entry_ids = [entry.id for entry in entries]

        existing_review = db.scalar(
            select(ReportEntryReview.id)
            .where(ReportEntryReview.entry_id.in_(entry_ids))
            .limit(1)
        )

        if existing_review is not None:
            raise HTTPException(
                status_code=409,
                detail="This draft already contains a review decision",
            )

        # ----------------------------------------------------
        # Validate contributions while all involved employees
        # remain locked.
        #
        # The helper checks:
        # - Contribution links did not change.
        # - Sources are submitted junior reports.
        # - Reporting dates match.
        # - This senior approved each linked entry.
        # - Linked revisions have not been superseded.
        # ----------------------------------------------------

        contribution_count = validate_submission_contributions(
            db=db,
            senior_revision_id=revision.id,
            senior_user_id=employee.id,
            report_type=report.report_type,
            requirement=requirement,
            expected_snapshot=initial_contributions,
        )

        # ----------------------------------------------------
        # Validate saved content and junior reviewers.
        #
        # Do not require current task ownership here:
        # earlier work remains attributable to its author
        # after task reassignment.
        # ----------------------------------------------------

        for entry in entries:
            if (
                not entry.completed_work
                or not entry.completed_work.strip()
                or len(entry.completed_work) > 1000
                or not entry.remaining_work
                or not entry.remaining_work.strip()
                or len(entry.remaining_work) > 1000
                or (
                    entry.blocker_note is not None
                    and len(entry.blocker_note) > 500
                )
            ):
                raise HTTPException(
                    status_code=409,
                    detail=f"Entry {entry.id} has invalid or incomplete text",
                )

            if report.report_type == ReportType.senior_report:
                if entry.reviewer_id is not None:
                    raise HTTPException(
                        status_code=409,
                        detail="A senior report entry has an unexpected reviewer",
                    )
                continue

            reviewer = users.get(entry.reviewer_id)

            if (
                reviewer is None
                or not reviewer.is_active
                or reviewer.role != UserRole.employee
                or reviewer.seniority != Seniority.senior
                or employee.specialty_id is None
                or reviewer.specialty_id != employee.specialty_id
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Entry {entry.id} needs an active senior reviewer "
                        "with the same specialty"
                    ),
                )

            project_id = entry.project_id

            if entry.task_id is not None:
                task = tasks[entry.task_id]

                if task.parent_task_id is None:
                    raise HTTPException(
                        status_code=409,
                        detail="Junior task entries must refer to subtasks",
                    )

                project_id = main_tasks[
                    task.parent_task_id
                ].project_id

            if project_id is not None:
                membership_id = db.scalar(
                    select(ProjectMembership.id)
                    .where(
                        ProjectMembership.project_id == project_id,
                        ProjectMembership.user_id == reviewer.id,
                        ProjectMembership.left_at.is_(None),
                    )
                    .limit(1)
                )

                if membership_id is None:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"Entry {entry.id}'s reviewer is no longer "
                            "a current project member"
                        ),
                    )

        # ----------------------------------------------------
        # Freeze the revision and record its submission.
        # Use the time after validation finishes.
        # ----------------------------------------------------

        revision.submitted_at = datetime.now(timezone.utc)

        result = _submission_output(
            report,
            requirement,
            revision,
        )

        db.add(
            AuditEvent(
                actor_id=employee.id,
                action="daily_report_submitted",
                record_type="report_revision",
                record_id=revision.id,
                change_summary={
                    "report_id": report.id,
                    "requirement_id": requirement.id,
                    "version_number": revision.version_number,
                    "entry_count": len(entries),
                    "contribution_count": contribution_count,
                    "submitted_at": revision.submitted_at.isoformat(),
                    "due_at": requirement.due_at.isoformat(),
                    "is_late": result.is_late,
                    "delay_seconds": result.delay_seconds,
                },
            )
        )

        db.flush()
        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed during daily report submission"
        )

        raise HTTPException(
            status_code=503,
            detail="Report submission is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None