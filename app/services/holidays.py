import logging
from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.holidays import (
    HolidayCreate,
    HolidayOut,
    HolidayUpdate,
)
from model import AuditEvent, OfficeHoliday, User, UserRole


logger = logging.getLogger(__name__)


# ============================================================
# MANAGER CHECK
# Protects write operations even if this service is called
# from somewhere other than an API endpoint.
# ============================================================

def check_manager(manager: User) -> None:
    if (
        not manager.is_active
        or manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only an active Admin/Manager can manage holidays",
        )


# ============================================================
# CREATE HOLIDAY
# Saves the holiday and its audit event together.
# ============================================================

def create_holiday(
    db: Session,
    data: HolidayCreate,
    manager: User,
) -> HolidayOut:
    check_manager(manager)

    # Monday = 0, Saturday = 5, Sunday = 6.
    # Weekends are already non-working days.
    if data.holiday_date.weekday() >= 5:
        raise HTTPException(
            status_code=422,
            detail=(
                "Saturday and Sunday are already holidays. "
                "Choose a weekday for an office holiday."
            ),
        )

    try:
        existing_id = db.scalar(
            select(OfficeHoliday.id).where(
                OfficeHoliday.holiday_date == data.holiday_date
            )
        )

        if existing_id is not None:
            raise HTTPException(
                status_code=409,
                detail="An office holiday already exists on this date",
            )

        holiday = OfficeHoliday(
            holiday_date=data.holiday_date,
            name=data.name,
            created_by=manager.id,
        )

        db.add(holiday)
        db.flush()

        db.add(
            AuditEvent(
                actor_id=manager.id,
                action="office_holiday_created",
                record_type="office_holiday",
                record_id=holiday.id,
                change_summary={
                    "holiday_date": holiday.holiday_date.isoformat(),
                    "name": holiday.name,
                },
            )
        )

        result = HolidayOut.model_validate(holiday)

        db.commit()

        return result

    except IntegrityError as exc:
        db.rollback()

        # The unique date constraint also protects against two
        # managers creating the same holiday simultaneously.
        diagnostic = getattr(exc.orig, "diag", None)
        constraint_name = getattr(
            diagnostic,
            "constraint_name",
            None,
        )

        if constraint_name == "office_holidays_holiday_date_key":
            raise HTTPException(
                status_code=409,
                detail="An office holiday already exists on this date",
            ) from None

        logger.error("Database constraint failed creating holiday")

        raise HTTPException(
            status_code=503,
            detail="Holiday creation is temporarily unavailable",
        ) from None

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed creating holiday")

        raise HTTPException(
            status_code=503,
            detail="Holiday creation is temporarily unavailable",
        ) from None


# ============================================================
# LIST HOLIDAYS
# Optional date range with pagination.
# Authentication will be required by the API router.
# ============================================================

def list_holidays(
    db: Session,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[HolidayOut]:
    if (
        start_date is not None
        and end_date is not None
        and end_date < start_date
    ):
        raise HTTPException(
            status_code=422,
            detail="End date cannot be before start date",
        )

    if limit < 1 or limit > 100 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="Limit must be 1–100 and offset must be zero or greater",
        )

    try:
        statement = select(OfficeHoliday)

        if start_date is not None:
            statement = statement.where(
                OfficeHoliday.holiday_date >= start_date
            )

        if end_date is not None:
            statement = statement.where(
                OfficeHoliday.holiday_date <= end_date
            )

        statement = (
            statement
            .order_by(
                OfficeHoliday.holiday_date,
                OfficeHoliday.id,
            )
            .offset(offset)
            .limit(limit)
        )

        holidays = db.scalars(statement).all()

        return [
            HolidayOut.model_validate(holiday)
            for holiday in holidays
        ]

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed listing holidays")

        raise HTTPException(
            status_code=503,
            detail="Holiday listing is temporarily unavailable",
        ) from None


# ============================================================
# RENAME HOLIDAY
# Changes the name while preserving its date and creator.
# ============================================================

def rename_holiday(
    db: Session,
    holiday_id: int,
    data: HolidayUpdate,
    manager: User,
) -> HolidayOut:
    check_manager(manager)

    if holiday_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Holiday ID must be greater than zero",
        )

    try:
        holiday = db.scalar(
            select(OfficeHoliday)
            .where(OfficeHoliday.id == holiday_id)
            .with_for_update()
        )

        if holiday is None:
            raise HTTPException(
                status_code=404,
                detail="Holiday not found",
            )

        previous_name = holiday.name

        if previous_name != data.name:
            holiday.name = data.name

            db.add(
                AuditEvent(
                    actor_id=manager.id,
                    action="office_holiday_renamed",
                    record_type="office_holiday",
                    record_id=holiday.id,
                    change_summary={
                        "before": previous_name,
                        "after": data.name,
                    },
                )
            )

        db.flush()

        result = HolidayOut.model_validate(holiday)

        db.commit()

        return result

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed renaming holiday")

        raise HTTPException(
            status_code=503,
            detail="Holiday update is temporarily unavailable",
        ) from None