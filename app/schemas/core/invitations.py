"""Invitations request and response schemas."""

from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class InvitationAccept(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        hide_input_in_errors=True,
    )

    token: str = Field(
        min_length=43,
        max_length=43,
        strict=True,
        repr=False,
    )

    password: str = Field(
        min_length=15,
        max_length=128,
        strict=True,
        repr=False,
    )


class InvitationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    invited_by: int

    created_at: datetime
    expires_at: datetime

    accepted_at: Optional[datetime]
    revoked_at: Optional[datetime]


class InvitationCreateOut(InvitationOut):
    # The endpoint must return this only when
    # invitation_local_testing is enabled.
    #
    # repr=False hides it from the model representation,
    # but does not exclude it from JSON responses.
    token: str | None = Field(
        default=None,
        repr=False,
    )

    email_delivery: Literal[
        "not_attempted",
        "sent",
        "failed",
        "delivery_unknown",
    ] = "not_attempted"

    # Safe explanation for the manager.
    # Never include tokens, credentials, or raw SMTP replies.
    email_delivery_detail: str | None = None
