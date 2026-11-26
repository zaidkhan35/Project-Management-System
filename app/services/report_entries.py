import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.daily_reports import (
    DailyReportDraftCreate,
    ReportEntryInput,
    ReportEntryOut,
)
from app.services.daily_reports import _lock_entry_targets
from app.services.report_history import (
    get_report_checkpoint,
    get_task_owner_at,
    was_project_member_at,
)
from app.services.report_work_date import validate_report_work_date
from model import (
    AuditEvent,
    DailyReport,
    ProjectMembership,
    ReportEntry,
    ReportRequirement,
    ReportRevision,
    ReportType,
    Seniority,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# ADD ONE ENTRY TO MY DRAFT
#
# - Only the author can add entries.
# - Only the latest unsubmitted revision can be changed.
# - Today and eligible past work dates are supported.
# - Author ownership/membership use the reporting checkpoint.
# - Reviewers must currently be eligible.
#
# Lock order:
# projects -> tasks -> users -> requirement -> report -> revision
#
# This service owns the transaction.
# ============================================================

def add_my_draft_entry(
    db: Session,
    revision_id: int,
    data: ReportEntryInput,
    current_user: User,
) -> ReportEntryOut:
    if (
        not current_user.is_active
        or current_user.role != UserRole.employee
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "Only active employees can add entries "
                "to their own drafts"
            ),
        )

    if revision_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Revision ID must be greater than zero",
        )

    try:
        # ----------------------------------------------------
        # LOCATE THE AUTHOR'S REVISION
        # Do not expose another employee's report.
        # ----------------------------------------------------

        info = db.execute(
            select(
                ReportRequirement.id.label("requirement_id"),
                DailyReport.id.label("report_id"),
                ReportRequirement.work_date.label("work_date"),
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

        # Archived targets are checked against the report's work date.
        tasks, mains, project_ids = _lock_entry_targets(
            db=db,
            data=DailyReportDraftCreate(entries=[data]),
            work_date=info.work_date,
        )

        # ----------------------------------------------------
        # LOCK AUTHOR AND POTENTIAL REVIEWERS
        # ----------------------------------------------------

        reviewer_ids = {
            task.reviewer_id
            for task in tasks.values()
            if task.reviewer_id is not None
        }

        users = db.scalars(
            select(User)
            .where(
                User.id.in_(
                    reviewer_ids | {current_user.id}
                )
            )
            .order_by(User.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        users_by_id = {
            user.id: user
            for user in users
        }

        employee = users_by_id.get(current_user.id)

        if (
            employee is None
            or not employee.is_active
            or employee.role != UserRole.employee
        ):
            raise HTTPException(
                status_code=403,
                detail="Your employee account is unavailable",
            )

        if employee.seniority not in {
            Seniority.junior,
            Seniority.senior,
        }:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Employee seniority must be configured "
                    "before reporting"
                ),
            )

        # ----------------------------------------------------
        # LOCK REQUIREMENT, REPORT, AND LATEST REVISION
        # ----------------------------------------------------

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
            .where(
                ReportRevision.report_id == report.id
            )
            .order_by(
                ReportRevision.version_number.desc()
            )
            .limit(1)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if (
            revision is None
            or revision.id != revision_id
            or revision.submitted_at is not None
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Entries can be added only to the "
                    "latest unsubmitted revision"
                ),
            )

        expected_type = (
            ReportType.junior_update
            if employee.seniority == Seniority.junior
            else ReportType.senior_report
        )

        if report.report_type != expected_type:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Your seniority has changed since this report "
                    "was created. Contact the manager."
                ),
            )

        # ----------------------------------------------------
        # CHECK THE REPORT'S WORK DATE
        # Exemptions use that date, not today's date.
        # ----------------------------------------------------

        now = datetime.now(timezone.utc)

        validate_report_work_date(
            db=db,
            requirement=requirement,
            employee_id=employee.id,
            now=now,
        )

        checkpoint = get_report_checkpoint(
            requirement.work_date,
            now=now,
        )

        # ----------------------------------------------------
        # ENTRY LIMIT AND DUPLICATE CHECK
        # Revision locks serialize concurrent additions.
        # ----------------------------------------------------

        existing_entries = db.execute(
            select(
                ReportEntry.task_id,
                ReportEntry.project_id,
            )
            .where(
                ReportEntry.revision_id == revision.id
            )
        ).all()

        if len(existing_entries) >= 30:
            raise HTTPException(
                status_code=409,
                detail=(
                    "A report revision can contain "
                    "at most 30 entries"
                ),
            )

        if any(
            row.task_id == data.task_id
            and row.project_id == data.project_id
            for row in existing_entries
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "An entry for this task, project, or general "
                    "daily update already exists. Edit that entry instead."
                ),
            )

        # ----------------------------------------------------
        # AUTHOR'S HISTORICAL PROJECT MEMBERSHIP
        # ----------------------------------------------------

        for project_id in sorted(project_ids):
            if not was_project_member_at(
                db=db,
                project_id=project_id,
                user_id=employee.id,
                checkpoint=checkpoint,
            ):
                raise HTTPException(
                    status_code=403,
                    detail=(
                        "You were not a member of this project "
                        "at the reporting checkpoint for this work date"
                    ),
                )

        # ----------------------------------------------------
        # HISTORICAL TASK OWNERSHIP AND CURRENT REVIEWER
        # ----------------------------------------------------

        reviewer_id = None

        if data.task_id is not None:
            task = tasks[data.task_id]

            owner_id = get_task_owner_at(
                db=db,
                task_id=task.id,
                checkpoint=checkpoint,
            )

            if owner_id != employee.id:
                raise HTTPException(
                    status_code=403,
                    detail=(
                        "This task was not assigned to you "
                        "at the reporting checkpoint for this work date"
                    ),
                )

            if employee.seniority == Seniority.junior:
                if task.parent_task_id is None:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "Junior task entries must reference "
                            "assigned subtasks"
                        ),
                    )

                reviewer = users_by_id.get(task.reviewer_id)
                project_id = mains[
                    task.parent_task_id
                ].project_id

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
                            "The subtask needs an eligible active "
                            "senior reviewer with the same specialty"
                        ),
                    )

                # The reviewer must be eligible to review NOW.
                # Historical author membership is checked separately.
                reviewer_membership_id = db.scalar(
                    select(ProjectMembership.id)
                    .where(
                        ProjectMembership.project_id == project_id,
                        ProjectMembership.user_id == reviewer.id,
                        ProjectMembership.left_at.is_(None),
                    )
                    .limit(1)
                )

                if reviewer_membership_id is None:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "The reviewer must be a current "
                            "member of this project"
                        ),
                    )

                reviewer_id = reviewer.id

            elif task.parent_task_id is not None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Senior task entries must reference "
                        "assigned main tasks"
                    ),
                )

        # Project-only and general junior entries keep a NULL
        # reviewer until the manager assigns one.
        entry = ReportEntry(
            revision_id=revision.id,
            task_id=data.task_id,
            project_id=data.project_id,
            completed_work=data.completed_work,
            remaining_work=data.remaining_work,
            blocker_note=data.blocker_note,
            reviewer_id=reviewer_id,
        )

        db.add(entry)
        db.flush()

        # ----------------------------------------------------
        # AUDIT AND COMMIT
        # Do not copy report text into the audit event.
        # ----------------------------------------------------

        db.add(
            AuditEvent(
                actor_id=employee.id,
                action="report_draft_entry_added",
                record_type="report_entry",
                record_id=entry.id,
                change_summary={
                    "report_id": report.id,
                    "revision_id": revision.id,
                    "task_id": entry.task_id,
                    "project_id": entry.project_id,
                    "reviewer_id": entry.reviewer_id,
                    "work_date": requirement.work_date.isoformat(),
                    "ownership_checkpoint": checkpoint.isoformat(),
                },
            )
        )

        result = ReportEntryOut.model_validate(entry)

        db.commit()
        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed adding report draft entry"
        )

        raise HTTPException(
            status_code=503,
            detail="Adding report entries is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None