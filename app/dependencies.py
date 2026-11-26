import logging
import re
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from model import AuthSession, User, UserRole
from security import hash_session_token


logger = logging.getLogger(__name__)


# ============================================================
# CURRENT USER
# Checks the session cookie and returns the logged-in user.
# ============================================================

def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=401,
        detail="Please log in again",
        headers={"Cache-Control": "no-store"},
    )

    raw_token = request.cookies.get(
        settings.session_cookie_name
    )

    # Session tokens contain 43 URL-safe characters.
    # Reject malformed tokens before querying the database.
    if (
        raw_token is None
        or re.fullmatch(r"[A-Za-z0-9_-]{43}", raw_token) is None
    ):
        raise unauthorized

    token_hash = hash_session_token(raw_token)
    now = datetime.now(timezone.utc)

    try:
        # The session must be unexpired and unrevoked.
        # Its user account must still be active.
        user = db.scalar(
            select(User)
            .join(
                AuthSession,
                AuthSession.user_id == User.id,
            )
            .where(
                AuthSession.token_hash == token_hash,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
                User.is_active.is_(True),
            )
        )

    except SQLAlchemyError:
        logger.error(
            "Database operation failed during session verification"
        )

        raise HTTPException(
            status_code=503,
            detail="Session verification is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    if user is None:
        raise unauthorized

    return user


# ============================================================
# MANAGER PERMISSION
# Allows access only to an authenticated Admin/Manager.
# ============================================================

def require_manager(
    current_user: User = Depends(get_current_user),
) -> User:
    if current_user.role != UserRole.admin_manager:
        raise HTTPException(
            status_code=403,
            detail="Only an Admin/Manager can perform this action",
            headers={"Cache-Control": "no-store"},
        )

    return current_user