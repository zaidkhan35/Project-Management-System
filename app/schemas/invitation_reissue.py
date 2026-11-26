from pydantic import BaseModel, ConfigDict, Field


# ============================================================
# INVITATION REISSUE INPUT
#
# User ID comes from the endpoint URL.
# Supply the latest invitation ID reviewed by the manager.
# ============================================================

class InvitationReissueCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_invitation_id: int = Field(
        gt=0,
        strict=True,
    )