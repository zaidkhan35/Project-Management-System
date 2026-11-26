from pydantic import BaseModel, ConfigDict, Field


# ============================================================
# ADD AN APPROVED JUNIOR ENTRY TO A SENIOR DRAFT
#
# The senior revision ID comes from the endpoint URL.
# The request identifies the approved junior entry.
#
# Employee identity comes from the authenticated session.
# ============================================================

class ReportContributionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    junior_entry_id: int = Field(
        gt=0,
        strict=True,
    )


# ============================================================
# CONTRIBUTION OUTPUT
# Matches the existing ReportContribution database model.
#
# This is a reference to the original junior entry.
# It does not duplicate or overwrite the junior's text.
# ============================================================

class ReportContributionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    senior_revision_id: int
    junior_entry_id: int