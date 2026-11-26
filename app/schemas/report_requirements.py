from datetime import date, datetime

from pydantic import BaseModel, ConfigDict

from model import RequirementState


# ============================================================
# REPORT REQUIREMENT OUTPUT
#
# One employee + one date.
#
# requirement_state:
# - required: the employee must submit a report.
# - exempt: reporting is not required for this date.
#
# exemption_reason contains only a generic explanation,
# such as "Weekend", "Office holiday", or "Approved leave".
# Private leave reasons and leave-request IDs are excluded.
# ============================================================

class ReportRequirementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    work_date: date

    # Stored in UTC; displayed in Pakistan time.
    due_at: datetime

    requirement_state: RequirementState
    exemption_reason: str | None

    created_at: datetime