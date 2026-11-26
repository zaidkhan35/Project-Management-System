from pydantic import BaseModel, ConfigDict, Field


# ============================================================
# CREATE A CORRECTION DRAFT
#
# The submitted revision ID comes from the endpoint URL.
# The employee briefly explains why they are reopening it.
#
# The server determines:
# - Report ownership.
# - Whether changes were requested.
# - The new revision number.
# - Who reopened the report and when.
# ============================================================

class ReportCorrectionCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    reopen_reason: str = Field(
        min_length=5,
        max_length=1000,
    )