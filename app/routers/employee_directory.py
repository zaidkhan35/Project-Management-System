"""Read-only team directory. User management remains manager-only."""
import logging
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app.dependencies import get_current_user
from app.schemas.employee_directory import DirectoryPage, DirectoryPerson
from database import get_db
from model import Seniority, Specialty, User

router = APIRouter(tags=["Employee directory"])

@router.get("/employees/directory", response_model=DirectoryPage)
def employee_directory(
    response: Response,
    q: str = Query(default="", max_length=150),
    specialty: int | None = Query(default=None, gt=0),
    level: Seniority | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # get_current_user authenticates active accounts; inactive people are hidden.
    filters = [User.is_active.is_(True)]
    if q.strip():
        # Treat wildcard characters as ordinary search text.
        term = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        filters.append(or_(User.full_name.ilike(f"%{term}%", escape="\\"), Specialty.name.ilike(f"%{term}%", escape="\\")))
    if specialty is not None:
        filters.append(User.specialty_id == specialty)
    if level is not None:
        filters.append(User.seniority == level)
    try:
        total = db.scalar(select(func.count()).select_from(User).outerjoin(Specialty, User.specialty_id == Specialty.id).where(*filters))
        # Select only allowed columns, never serialize a User object.
        rows = db.execute(select(User.id, User.full_name, User.role, User.seniority, User.specialty_id, Specialty.name.label("specialty_name")).outerjoin(Specialty, User.specialty_id == Specialty.id).where(*filters).order_by(func.lower(User.full_name), User.id).limit(limit).offset(offset)).mappings().all()
        result = DirectoryPage(items=[DirectoryPerson(**row) for row in rows], total=total or 0, limit=limit, offset=offset)
    except SQLAlchemyError:
        logging.getLogger(__name__).exception("Directory query failed")
        raise HTTPException(503, "Team directory unavailable. Please retry.", headers={"Cache-Control": "no-store"}) from None
    response.headers["Cache-Control"] = "no-store"
    return result
