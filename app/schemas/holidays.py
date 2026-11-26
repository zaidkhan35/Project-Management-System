from datetime import date

from pydantic import BaseModel, ConfigDict, Field


# ============================================================
# CREATE HOLIDAY
# The manager supplies the date and holiday name.
# created_by comes from the authenticated manager.
# ============================================================

class HolidayCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    holiday_date: date
    name: str = Field(min_length=2, max_length=150)


# ============================================================
# RENAME HOLIDAY
# Date changes will be handled separately to protect
# reporting history.
# ============================================================

class HolidayUpdate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str = Field(min_length=2, max_length=150)


# ============================================================
# HOLIDAY OUTPUT
# Matches the existing OfficeHoliday database model.
# ============================================================

class HolidayOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    holiday_date: date
    name: str
    created_by: int