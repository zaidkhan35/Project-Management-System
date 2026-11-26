import math
import time
from collections import deque
from threading import Lock

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


# ============================================================
# LOGIN AND PASSWORD RESET RATE LIMITING
#
# In-memory limits for ONE API process.
# Counters reset when the process restarts.
#
# Each endpoint has a separate counter per client IP.
# Requests allowed through the limiter count even if they
# later fail validation or authentication.
# Successful login requests also count.
#
# Does not read or store emails, passwords, or tokens.
#
# The existing class name is retained for compatibility.
# ============================================================

class PasswordResetRateLimitMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        request_limit: int = 30,
        confirm_limit: int = 60,
        window_seconds: int = 900,
        max_keys: int = 10000,
        login_limit: int = 30,
    ):
        if min(
            request_limit,
            confirm_limit,
            login_limit,
            window_seconds,
            max_keys,
        ) < 1:
            raise ValueError("Rate-limit settings must be positive")

        self.app = app
        self.window_seconds = window_seconds
        self.max_keys = max_keys

        self.limits = {
            "/auth/login": login_limit,
            "/auth/password-reset/request": request_limit,
            "/auth/password-reset/confirm": confirm_limit,
        }

        self.attempts: dict[
            tuple[str, str], deque[float]
        ] = {}

        self.lock = Lock()
        self.last_cleanup = time.monotonic()

    def check_limit(
        self,
        client_ip: str,
        path: str,
    ) -> tuple[int, int] | None:
        # No awaiting while the lock is held.
        with self.lock:
            now = time.monotonic()
            cutoff = now - self.window_seconds

            # Remove inactive clients periodically.
            if now - self.last_cleanup >= 60:
                expired_keys = [
                    key
                    for key, timestamps in self.attempts.items()
                    if not timestamps or timestamps[-1] <= cutoff
                ]

                for key in expired_keys:
                    del self.attempts[key]

                self.last_cleanup = now

            key = (client_ip, path)
            timestamps = self.attempts.get(key)

            if timestamps is None:
                # Bound memory use. Do not evict active counters,
                # which could let clients bypass their limits.
                if len(self.attempts) >= self.max_keys:
                    return 503, 60

                timestamps = deque()
                self.attempts[key] = timestamps

            # Discard attempts outside the sliding window.
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            if len(timestamps) >= self.limits[path]:
                retry_after = max(
                    1,
                    math.ceil(
                        timestamps[0]
                        + self.window_seconds
                        - now
                    ),
                )

                # Rejected requests do not extend the window.
                return 429, retry_after

            timestamps.append(now)
            return None

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
        ):
            await self.app(scope, receive, send)
            return

        # Apply the same counter to trailing-slash requests.
        path = scope["path"].rstrip("/")

        if path not in self.limits:
            await self.app(scope, receive, send)
            return

        # Use the server-provided client address.
        # Never read X-Forwarded-For directly here.
        # Deployment must restrict which proxies the server trusts.
        client = scope.get("client")
        client_ip = client[0] if client else "unknown-client"

        rejection = self.check_limit(client_ip, path)

        if rejection is not None:
            status_code, retry_after = rejection

            if status_code == 429:
                detail = (
                    "Too many login attempts. Try again later."
                    if path == "/auth/login"
                    else (
                        "Too many password reset attempts. "
                        "Try again later."
                    )
                )
            else:
                detail = (
                    "Authentication is temporarily unavailable. "
                    "Try again later."
                )

            response = JSONResponse(
                status_code=status_code,
                content={"detail": detail},
                headers={
                    "Retry-After": str(retry_after),
                    "Cache-Control": "no-store",
                },
            )

            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)