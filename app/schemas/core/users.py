"""Users request and response schemas."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator
from model import Seniority, UserRole


class UserInvite(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr = Field(max_length=254)

    role: UserRole = UserRole.employee
    seniority: Optional[Seniority] = None
    specialty_id: Optional[int] = Field(default=None, gt=0)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()

    @model_validator(mode="after")
    def check_employee_details(self):
        if self.role == UserRole.employee:
            if self.seniority is None:
                raise ValueError(
                    "An employee must have a seniority: senior or junior"
                )

            if self.specialty_id is None:
                raise ValueError(
                    "An employee must have a specialty"
                )

        return self


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: EmailStr
    role: UserRole

    seniority: Optional[Seniority]
    specialty_id: Optional[int]

    is_active: bool
    created_at: datetime
