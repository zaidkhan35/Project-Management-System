import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.common.password_reset_rate_limit import (
    PasswordResetRateLimitMiddleware,
)


class LoginRateLimitTests(unittest.TestCase):
    def setUp(self):
        # Control time so tests never need to sleep.
        clock_patch = patch(
            "app.common.password_reset_rate_limit.time.monotonic",
            return_value=1000.0,
        )
        self.clock = clock_patch.start()
        self.addCleanup(clock_patch.stop)

        app = FastAPI()

        app.add_middleware(
            PasswordResetRateLimitMiddleware,
            login_limit=2,
            request_limit=2,
            confirm_limit=2,
            window_seconds=60,
        )

        # Dummy endpoints: no real authentication or database.
        @app.post("/auth/login")
        def login():
            return {"message": "Dummy login"}

        @app.post("/auth/password-reset/request")
        def request_reset():
            return {"message": "Dummy reset request"}

        @app.post("/auth/password-reset/confirm")
        def confirm_reset():
            return {"message": "Dummy reset confirmation"}

        @app.get("/health")
        def health():
            return {"status": "ok"}

        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def exhaust_login_limit(self):
        for _ in range(2):
            response = self.client.post("/auth/login")
            self.assertEqual(response.status_code, 200)

    def test_third_login_is_blocked(self):
        self.exhaust_login_limit()

        response = self.client.post("/auth/login")

        self.assertEqual(response.status_code, 429)
        self.assertEqual(
            response.json()["detail"],
            "Too many login attempts. Try again later.",
        )
        self.assertEqual(response.headers["Retry-After"], "60")
        self.assertEqual(
            response.headers["Cache-Control"],
            "no-store",
        )

    def test_login_allowed_when_window_expires(self):
        self.exhaust_login_limit()

        self.clock.return_value = 1060.0

        response = self.client.post("/auth/login")

        self.assertEqual(response.status_code, 200)

    def test_rejected_request_does_not_extend_window(self):
        self.exhaust_login_limit()

        self.clock.return_value = 1030.0

        blocked = self.client.post("/auth/login")

        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked.headers["Retry-After"], "30")

        self.clock.return_value = 1060.0

        allowed = self.client.post("/auth/login")

        self.assertEqual(allowed.status_code, 200)

    def test_password_reset_counters_are_separate(self):
        self.exhaust_login_limit()

        for path in (
            "/auth/password-reset/request",
            "/auth/password-reset/confirm",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    self.client.post(path).status_code,
                    200,
                )
                self.assertEqual(
                    self.client.post(path).status_code,
                    200,
                )
                self.assertEqual(
                    self.client.post(path).status_code,
                    429,
                )

    def test_forwarded_header_does_not_bypass_limit(self):
        self.exhaust_login_limit()

        response = self.client.post(
            "/auth/login",
            headers={"X-Forwarded-For": "203.0.113.20"},
        )

        self.assertEqual(response.status_code, 429)

    def test_trailing_slash_uses_same_counter(self):
        self.exhaust_login_limit()

        response = self.client.post(
            "/auth/login/",
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 429)

    def test_health_is_not_limited(self):
        self.exhaust_login_limit()

        for _ in range(5):
            response = self.client.get("/health")
            self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()