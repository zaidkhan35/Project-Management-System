import logging
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from model import OfficeHoliday


logger = logging.getLogger(__name__)


# ============================================================
# WEEKEND CHECK
# Monday = 0, Saturday = 5, Sunday = 6.
# Does not require a database connection.
# ============================================================

def is_weekend(day: date) -> bool:
    return day.weekday() >= 5


# ============================================================
# WORKING-DAY CHECK
# Returns False for weekends or recorded office holidays.
# ============================================================

def is_working_day(
    db: Session,
    day: date,
) -> bool:
    if is_weekend(day):
        return False

    try:
        holiday_id = db.scalar(
            select(OfficeHoliday.id).where(
                OfficeHoliday.holiday_date == day
            )
        )

        return holiday_id is None

    except SQLAlchemyError:
        logger.error(
            "Database operation failed checking working day"
        )

        raise HTTPException(
            status_code=503,
            detail="Office calendar is temporarily unavailable",
        ) from None


# ============================================================
# COUNT WORKING DAYS
# Includes both the start date and end date.
# Fetches holidays once instead of querying for every day.
# ============================================================

def count_working_days(
    db: Session,
    start_date: date,
    end_date: date,
) -> int:
    if end_date < start_date:
        raise HTTPException(
            status_code=422,
            detail="End date cannot be before start date",
        )

    try:
        holiday_dates = set(
            db.scalars(
                select(OfficeHoliday.holiday_date).where(
                    OfficeHoliday.holiday_date >= start_date,
                    OfficeHoliday.holiday_date <= end_date,
                )
            ).all()
        )

    except SQLAlchemyError:
        logger.error(
            "Database operation failed reading office calendar"
        )

        raise HTTPException(
            status_code=503,
            detail="Office calendar is temporarily unavailable",
        ) from None

    total_days = (end_date - start_date).days + 1

    # Each complete seven-day period contains five weekdays.
    complete_weeks, remaining_days = divmod(total_days, 7)
    working_days = complete_weeks * 5

    for offset in range(remaining_days):
        weekday = (start_date.weekday() + offset) % 7

        if weekday < 5:
            working_days += 1

    # Subtract only holidays that fall on weekdays.
    for holiday_date in holiday_dates:
        if not is_weekend(holiday_date):
            working_days -= 1

    return working_days


# ============================================================
# NEXT WORKING DAY
# Searches strictly after the supplied date.
# Skips weekends and recorded office holidays.
# ============================================================

def next_working_day(
    db: Session,
    after_date: date,
) -> date:
    candidate = after_date

    while candidate < date.max:
        candidate += timedelta(days=1)

        if is_working_day(db, candidate):
            return candidate

    raise HTTPException(
        status_code=422,
        detail="No later date is available within the supported date range",
    )