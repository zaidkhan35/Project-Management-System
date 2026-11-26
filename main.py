"""Application entry point. Run: python -m uvicorn main:app --reload."""

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from app.common.core_errors import request_validation_error_handler
from app.common.password_reset_rate_limit import (
    PasswordResetRateLimitMiddleware,
)
from app.routers.core.registry import register_routers
from config import settings


app = FastAPI(
    title=settings.app_name,
    description="Internal project and task management system.",
    version="0.1.0",
)


# Separate limits per endpoint and client IP.
# Register this middleware only once.
app.add_middleware(
    PasswordResetRateLimitMiddleware,
    request_limit=30,
    confirm_limit=60,
    login_limit=30,
    window_seconds=15 * 60,
    max_keys=10000,
)


app.add_exception_handler(
    RequestValidationError,
    request_validation_error_handler,
)


register_routers(app)