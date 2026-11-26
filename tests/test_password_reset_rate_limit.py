import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.common import password_reset_rate_limit as limiter


class PasswordResetRateLimitTests(unittest.TestCase):
    def setUp(self):
        clock_patch = patch.object(limiter.time, "monotonic")
        self.clock = clock_patch.start()
        self.clock.return_value = 1000.0
        self.addCleanup(clock_patch.stop)

        self.middleware = limiter.PasswordResetRateLimitMiddleware(
            app=MagicASGIApp(),
            request_limit=2,
            confirm_limit=3,
            window_seconds=60,
            max_keys=10,
        )

        self.request_path = "/auth/password-reset/request"
        self.confirm_path = "/auth/password-reset/confirm"

    def test_request_limit_blocks_third_attempt(self):
        check = self.middleware.check_limit

        self.assertIsNone(check("192.0.2.1", self.request_path))
        self.assertIsNone(check("192.0.2.1", self.request_path))

        self.assertEqual(
            check("192.0.2.1", self.request_path),
            (429, 60),
        )

    def test_confirmation_has_separate_counter(self):
        check = self.middleware.check_limit

        for _ in range(2):
            check("192.0.2.1", self.request_path)

        for _ in range(3):
            self.assertIsNone(
                check("192.0.2.1", self.confirm_path)
            )

        self.assertEqual(
            check("192.0.2.1", self.confirm_path),
            (429, 60),
        )

    def test_different_clients_have_separate_counters(self):
        check = self.middleware.check_limit

        for _ in range(2):
            check("192.0.2.1", self.request_path)

        self.assertIsNone(
            check("192.0.2.2", self.request_path)
        )

    def test_attempts_expire_at_window_boundary(self):
        check = self.middleware.check_limit

        for _ in range(2):
            check("192.0.2.1", self.request_path)

        self.clock.return_value = 1059.0
        self.assertEqual(
            check("192.0.2.1", self.request_path),
            (429, 1),
        )

        self.clock.return_value = 1060.0
        self.assertIsNone(
            check("192.0.2.1", self.request_path)
        )

    def test_sliding_window_retains_newer_attempts(self):
        check = self.middleware.check_limit

        check("192.0.2.1", self.request_path)

        self.clock.return_value = 1030.0
        check("192.0.2.1", self.request_path)

        self.clock.return_value = 1060.0

        # The first attempt expires; the second remains.
        self.assertIsNone(
            check("192.0.2.1", self.request_path)
        )
        self.assertEqual(
            check("192.0.2.1", self.request_path),
            (429, 30),
        )

    def test_capacity_limit_preserves_existing_counters(self):
        self.middleware.max_keys = 1
        check = self.middleware.check_limit

        self.assertIsNone(
            check("192.0.2.1", self.request_path)
        )
        self.assertEqual(
            check("192.0.2.2", self.request_path),
            (503, 60),
        )

        # The original client's counter was not evicted.
        self.assertIsNone(
            check("192.0.2.1", self.request_path)
        )
        self.assertEqual(
            check("192.0.2.1", self.request_path),
            (429, 60),
        )

    def test_cleanup_frees_expired_client_capacity(self):
        self.middleware.max_keys = 1
        check = self.middleware.check_limit

        check("192.0.2.1", self.request_path)

        self.clock.return_value = 1060.0

        self.assertIsNone(
            check("192.0.2.2", self.request_path)
        )
        self.assertEqual(len(self.middleware.attempts), 1)


class MagicASGIApp:
    async def __call__(self, scope, receive, send):
        raise AssertionError(
            "Direct counter tests should not call the application"
        )


class PasswordResetRateLimitHTTPTests(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.calls = 0

        @self.app.post("/auth/password-reset/request")
        def request_reset():
            self.calls += 1
            return {"message": "Accepted"}

        @self.app.get("/health")
        def health():
            return {"status": "ok"}

        self.app.add_middleware(
            limiter.PasswordResetRateLimitMiddleware,
            request_limit=2,
            confirm_limit=3,
            window_seconds=900,
        )

        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)

    def test_blocked_request_has_headers_and_skips_endpoint(self):
        path = "/auth/password-reset/request"

        self.assertEqual(self.client.post(path).status_code, 200)
        self.assertEqual(self.client.post(path).status_code, 200)

        response = self.client.post(path)

        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertGreater(int(response.headers["retry-after"]), 0)
        self.assertEqual(self.calls, 2)

    def test_forwarded_header_does_not_bypass_counter(self):
        path = "/auth/password-reset/request"

        for address in ("192.0.2.1", "192.0.2.2"):
            response = self.client.post(
                path,
                headers={"X-Forwarded-For": address},
            )
            self.assertEqual(response.status_code, 200)

        response = self.client.post(
            path,
            headers={"X-Forwarded-For": "192.0.2.3"},
        )

        self.assertEqual(response.status_code, 429)

    def test_unrelated_endpoint_is_not_limited(self):
        for _ in range(5):
            response = self.client.get("/health")
            self.assertEqual(response.status_code, 200)

    def test_trailing_slash_uses_same_counter(self):
        path = "/auth/password-reset/request"

        self.client.post(path)
        self.client.post(path)

        response = self.client.post(
            path + "/",
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 429)


if __name__ == "__main__":
    unittest.main()