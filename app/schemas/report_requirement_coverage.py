from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


# ============================================================
# ACTIVE EMPLOYEE MISSING TODAY'S REQUIREMENT
# No private account details are exposed.
# ============================================================

class MissingReportRequirementEmployeeOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int
    employee_name: str


# ============================================================
# TODAY'S REQUIREMENT COMPLETENESS
#
# Counts refer only to currently active employees.
# Manager accounts are excluded.
#
# is_complete means every expected requirement exists.
# It does NOT mean every employee submitted a report.
# ============================================================

class ReportRequirementCoverageOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    work_date: date
    checked_at: datetime

    expected_employee_count: int = Field(ge=0)
    existing_requirement_count: int = Field(ge=0)
    missing_employee_count: int = Field(ge=0)

    is_complete: bool

    missing_employees: list[MissingReportRequirementEmployeeOut]