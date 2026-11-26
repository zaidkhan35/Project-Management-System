from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from model import ReportType


# ============================================================
# DAILY REPORT SUBMISSION OUTPUT
#
# All values are calculated by the server.
# The employee cannot supply a submission time or late status.
# ============================================================

class DailyReportSubmissionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_id: int
    requirement_id: int

    revision_id: int
    version_number: int = Field(ge=1)

    report_type: ReportType

    submitted_at: datetime
    due_at: datetime

    is_late: bool

    # Zero when submitted on time.
    # Otherwise, elapsed seconds after the reporting deadline.
    delay_seconds: int = Field(ge=0)