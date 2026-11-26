from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ============================================================
# RECOVER A MISSING REQUIREMENT
#
# The employee ID comes from the URL.
# The manager supplies the work date and recovery reason.
# ============================================================

class ReportRequirementRecoveryCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    work_date: date

    reason: str = Field(
        min_length=10,
        max_length=1000,
    )

    confirm_reporting_expected: bool = Field(strict=True)

    @field_validator("confirm_reporting_expected")
    @classmethod
    def require_confirmation(cls, value: bool) -> bool:
        if not value:
            raise ValueError(
                "Confirm that the employee was expected to report "
                "on this date, subject to leave and holiday exemptions"
            )

        return value