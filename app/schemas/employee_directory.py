"""Public-to-authenticated-team fields; intentionally no email or account state."""
from pydantic import BaseModel
from model import Seniority, UserRole

class DirectoryPerson(BaseModel):
    id: int
    full_name: str
    role: UserRole
    seniority: Seniority | None
    specialty_id: int | None
    specialty_name: str | None

class DirectoryPage(BaseModel):
    items: list[DirectoryPerson]
    total: int
    limit: int
    offset: int
