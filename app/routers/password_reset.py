from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Header,
    HTTPException,
    Response,
)
from sqlalchemy.orm import Session

from app.schemas.password_reset import (
    PasswordResetConfirm,
    PasswordResetMessage,
    PasswordResetRequest,
)
from app.services.password_reset import confirm_password_reset
from app.services.password_reset_requests import (
    process_password_reset_request,
)
from config import settings
from database import get_db


router = APIRouter(
    prefix="/auth/password-reset",
    tags=["Password Reset"],
)


# ============================================================
# WRITE REQUEST HEADER
#
# These endpoints do not require login.
# They still follow the application's write-header convention.
# This header is not a replacement for rate limiting.
# ============================================================

def require_write_header(
    x_requested_with: str = Header(default=""),
) -> None:
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
            headers={"Cache-Control": "no-store"},
        )


# ============================================================
# REQUEST RESET EMAIL
#
# Return the same response for every valid email address.
# Account lookup and email delivery happen after the response.
# ============================================================

@router.post(
    "/request",
    response_model=PasswordResetMessage,
    status_code=202,
    dependencies=[Depends(require_write_header)],
)
def request_password_reset_endpoint(
    data: PasswordResetRequest,
    background_tasks: BackgroundTasks,
    response: Response,
):
    background_tasks.add_task(
        process_password_reset_request,
        email=str(data.email),
    )

    response.headers["Cache-Control"] = "no-store"

    return {
        "message": (
            "If an eligible account exists for this email, "
            "you will receive a password reset link. "
            "If you recently requested one, check your inbox "
            "and spam folder."
        ),
    }


# ============================================================
# CONFIRM PASSWORD RESET
#
# The token authorizes this operation; no login is required.
# The service revokes existing sessions after a successful reset.
# ============================================================

@router.post(
    "/confirm",
    response_model=PasswordResetMessage,
    dependencies=[Depends(require_write_header)],
)
def confirm_password_reset_endpoint(
    data: PasswordResetConfirm,
    response: Response,
    db: Session = Depends(get_db),
):
    result = confirm_password_reset(
        db=db,
        data=data,
    )

    # Remove the browser's old session cookie only after success.
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )

    response.headers["Cache-Control"] = "no-store"

    return result