"""Specialties operations extracted from main.py.

Route inputs are supplied explicitly; existing transactions and HTTP behavior
are preserved, including cookies, response headers and permission checks.
"""

from fastapi import HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from model import Specialty, User, UserRole
from app.schemas.core.specialties import SpecialtyCreate
from app.schemas.core.specialties import SpecialtyOut
from app.schemas.core.specialties import SpecialtyStatusUpdate
from app.schemas.core.specialties import SpecialtyUpdate
import logging

logger = logging.getLogger(__name__)


def create_specialty(*, data: SpecialtyCreate, response: Response, current_manager: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    try:
        specialty = Specialty(
            name=data.name,
            is_active=True,
        )

        db.add(specialty)

        # Obtain the ID and check database constraints.
        db.flush()

        specialty_output = SpecialtyOut.model_validate(specialty)

        db.commit()

    except IntegrityError as exc:
        db.rollback()

        # The existing unique index prevents duplicate names,
        # ignoring capitalization and surrounding spaces.
        diagnostic = getattr(exc.orig, "diag", None)
        constraint_name = getattr(
            diagnostic,
            "constraint_name",
            None,
        )

        if constraint_name == "uq_specialty_name":
            raise HTTPException(
                status_code=409,
                detail="A specialty with this name already exists",
            ) from None

        logger.error("Database constraint failed creating specialty")

        raise HTTPException(
            status_code=503,
            detail="Specialty creation is temporarily unavailable",
        ) from None

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed creating specialty")

        raise HTTPException(
            status_code=503,
            detail="Specialty creation is temporarily unavailable",
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return specialty_output


def list_specialties(*, response: Response, include_inactive: bool, current_user: User, db: Session):
    if (
        include_inactive
        and current_user.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only an Admin/Manager can view inactive specialties",
            headers={"Cache-Control": "no-store"},
        )

    try:
        statement = select(Specialty)

        # By default, hide inactive specialties.
        if not include_inactive:
            statement = statement.where(
                Specialty.is_active.is_(True)
            )

        statement = statement.order_by(
            Specialty.name,
            Specialty.id,
        )

        specialties = db.scalars(statement).all()

        result = [
            SpecialtyOut.model_validate(specialty)
            for specialty in specialties
        ]

    except SQLAlchemyError:
        logger.error("Database operation failed listing specialties")

        raise HTTPException(
            status_code=503,
            detail="Specialties are temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def save_specialty_changes(
    db: Session,
    specialty: Specialty,
) -> SpecialtyOut:
    try:
        db.flush()

        result = SpecialtyOut.model_validate(specialty)

        db.commit()

        return result

    except IntegrityError as exc:
        db.rollback()

        diagnostic = getattr(exc.orig, "diag", None)
        constraint_name = getattr(
            diagnostic,
            "constraint_name",
            None,
        )

        if constraint_name == "uq_specialty_name":
            raise HTTPException(
                status_code=409,
                detail="A specialty with this name already exists",
            ) from None

        logger.error("Database constraint failed updating specialty")

        raise HTTPException(
            status_code=503,
            detail="Specialty update is temporarily unavailable",
        ) from None

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed updating specialty")

        raise HTTPException(
            status_code=503,
            detail="Specialty update is temporarily unavailable",
        ) from None


def get_specialty_for_update(
    specialty_id: int,
    db: Session,
) -> Specialty:
    if specialty_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Specialty ID must be greater than zero",
        )

    try:
        specialty = db.scalar(
            select(Specialty)
            .where(Specialty.id == specialty_id)
            .with_for_update()
        )

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed finding specialty")

        raise HTTPException(
            status_code=503,
            detail="Specialty lookup is temporarily unavailable",
        ) from None

    if specialty is None:
        raise HTTPException(
            status_code=404,
            detail="Specialty not found",
        )

    return specialty


def rename_specialty(*, specialty_id: int, data: SpecialtyUpdate, response: Response, current_manager: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    specialty = get_specialty_for_update(specialty_id, db)

    specialty.name = data.name

    result = save_specialty_changes(db, specialty)

    response.headers["Cache-Control"] = "no-store"

    return result


def change_specialty_status(*, specialty_id: int, data: SpecialtyStatusUpdate, response: Response, current_manager: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    specialty = get_specialty_for_update(specialty_id, db)

    specialty.is_active = data.is_active

    result = save_specialty_changes(db, specialty)

    response.headers["Cache-Control"] = "no-store"

    return result
