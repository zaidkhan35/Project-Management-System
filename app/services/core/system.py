"""System operations extracted from main.py.

Route inputs are supplied explicitly; existing transactions and HTTP behavior
are preserved, including cookies, response headers and permission checks.
"""

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
import logging

logger = logging.getLogger(__name__)


def home():
    return {
        "message": "Project Management API is running",
        "docs": "/docs",
    }


def health_check(*, db: Session):
    try:
        db.execute(text("SELECT 1"))

    except SQLAlchemyError:
        logger.exception("Database health check failed")

        raise HTTPException(
            status_code=503,
            detail="Database is temporarily unavailable",
        ) from None

    return {
        "status": "ok",
        "database": "connected",
    }
