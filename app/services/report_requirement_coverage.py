import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.report_requirement_coverage import (
    MissingReportRequirementEmployeeOut,
    ReportRequirementCoverageOut,
)
from config import settings
from model import ReportRequirement, User, UserRole


logger = logging.getLogger(__name__)


# ============================================================
# CHECK TODAY'S REQUIREMENT COMPLETENESS
#
# Expected employees:
# - Active accounts.
# - Employee role.
#
# Manager accounts and inactive employees are excluded.
#
# A single query reads the employee roster and its matching
# requirements so counts come from the same database snapshot.
#
# Read-only: does not create or refresh requirements.
# ============================================================

def get_today_requirement_coverage(
    db: Session,
    current_manager: User,
) -> ReportRequirementCoverageOut:

    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active managers can check requirement completeness",
        )

    checked_at = datetime.now(timezone.utc)

    office_today = checked_at.astimezone(
        ZoneInfo(settings.app_timezone)
    ).date()

    try:
        # Keep the date condition inside the join.
        # Employees without a requirement must remain in
        # the results, with requirement_id set to None.
        rows = db.execute(
            select(
                User.id.label("employee_id"),
                User.full_name.label("employee_name"),
                ReportRequirement.id.label("requirement_id"),
            )
            .select_from(User)
            .outerjoin(
                ReportRequirement,
                and_(
                    ReportRequirement.user_id == User.id,
                    ReportRequirement.work_date == office_today,
                ),
            )
            .where(
                User.is_active.is_(True),
                User.role == UserRole.employee,
            )
            .order_by(User.id)
        ).mappings().all()

        missing_employees = [
            MissingReportRequirementEmployeeOut(
                employee_id=row["employee_id"],
                employee_name=row["employee_name"],
            )
            for row in rows
            if row["requirement_id"] is None
        ]

        # The database's unique (user_id, work_date)
        # constraint ensures one row per expected employee.
        expected_employee_count = len(rows)
        missing_employee_count = len(missing_employees)

        existing_requirement_count = (
            expected_employee_count - missing_employee_count
        )

        return ReportRequirementCoverageOut(
            work_date=office_today,
            checked_at=checked_at,
            expected_employee_count=expected_employee_count,
            existing_requirement_count=existing_requirement_count,
            missing_employee_count=missing_employee_count,
            is_complete=missing_employee_count == 0,
            missing_employees=missing_employees,
        )

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while checking requirement completeness"
        )

        raise HTTPException(
            status_code=503,
            detail="Requirement completeness is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None