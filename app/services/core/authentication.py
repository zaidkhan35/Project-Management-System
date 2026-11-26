"""Authentication operations extracted from main.py.

Route inputs are supplied explicitly; existing transactions and HTTP behavior
are preserved, including cookies, response headers and permission checks.
"""

from datetime import datetime, timedelta, timezone
from fastapi import HTTPException, Request, Response
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from config import settings
from model import AuthSession, User
from app.schemas.core.authentication import LoginRequest
from app.schemas.core.users import UserOut
from security import generate_session_token, hash_session_token, verify_password
import logging
from security import hash_password, generate_session_token

logger = logging.getLogger(__name__)
DUMMY_PASSWORD_HASH = hash_password(generate_session_token())


def login(*, data: LoginRequest, response: Response, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    try:
        # Lock the account during login to coordinate
        # with employee deactivation.
        user = db.scalar(
            select(User)
            .where(User.email == str(data.email))
            .with_for_update()
        )

        # Always perform password verification.
        stored_hash = DUMMY_PASSWORD_HASH

        if user is not None and user.password_hash:
            stored_hash = user.password_hash

        password_matches = verify_password(
            data.password,
            stored_hash,
        )

        if (
            user is None
            or not user.is_active
            or not user.password_hash
            or not password_matches
        ):
            raise HTTPException(
                status_code=401,
                detail="Invalid email or password",
                headers={"Cache-Control": "no-store"},
            )

        # Exclude password hashes and authentication secrets.
        user_output = UserOut.model_validate(user)

        raw_token = generate_session_token()

        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(
            hours=settings.session_expire_hours
        )

        auth_session = AuthSession(
            user_id=user.id,
            token_hash=hash_session_token(raw_token),
            created_at=now,
            expires_at=expires_at,
        )

        db.add(auth_session)
        db.commit()

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed during login")

        raise HTTPException(
            status_code=503,
            detail="Login is temporarily unavailable",
        ) from None

    # Issue the cookie only after saving the session.
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        max_age=settings.session_expire_hours * 60 * 60,
        expires=expires_at,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )

    response.headers["Cache-Control"] = "no-store"

    return user_output


def get_my_account(*, response: Response, current_user: User):
    response.headers["Cache-Control"] = "no-store"

    return current_user


def logout(*, request: Request, response: Response, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    raw_token = request.cookies.get(
        settings.session_cookie_name
    )

    # Logout also works when the cookie is missing or invalid.
    if raw_token and len(raw_token) == 43:
        try:
            token_hash = hash_session_token(raw_token)

            # Update only the session matching this browser token.
            # Already-revoked sessions keep their original timestamp.
            db.execute(
                update(AuthSession)
                .where(
                    AuthSession.token_hash == token_hash,
                    AuthSession.revoked_at.is_(None),
                )
                .values(
                    revoked_at=datetime.now(timezone.utc)
                )
            )

            db.commit()

        except SQLAlchemyError:
            db.rollback()

            logger.error("Database operation failed during logout")

            raise HTTPException(
                status_code=503,
                detail="Logout is temporarily unavailable. Please retry.",
                headers={"Cache-Control": "no-store"},
            ) from None

    # Clear the cookie after database revocation succeeds,
    # or when no usable cookie was supplied.
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )

    response.headers["Cache-Control"] = "no-store"

    return {
        "message": "Logged out successfully",
    }


def manager_access_check(*, response: Response, current_manager: User):
    response.headers["Cache-Control"] = "no-store"

    return {
        "message": "Manager access granted",
        "user_id": current_manager.id,
        "role": current_manager.role.value,
    }
