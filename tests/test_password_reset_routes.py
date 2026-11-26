import unittest
from unittest.mock import MagicMock, patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.routers import password_reset as routes
from config import settings
from database import get_db


class PasswordResetRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(routes.router)

        self.db = MagicMock()

        def override_db():
            yield self.db

        self.app.dependency_overrides[get_db] = override_db
        self.addCleanup(self.app.dependency_overrides.clear)

        # HTTPS lets us test the secure session-cookie configuration.
        self.client = TestClient(
            self.app,
            base_url="https://testserver",
        )
        self.addCleanup(self.client.close)

        self.headers = {"X-Requested-With": "office-pms"}

        # TestClient executes background tasks before returning.
        # Mock the processor to prevent database access and email.
        processor_patch = patch.object(
            routes,
            "process_password_reset_request",
        )
        self.processor = processor_patch.start()
        self.addCleanup(processor_patch.stop)

        confirm_patch = patch.object(
            routes,
            "confirm_password_reset",
            return_value={
                "message": (
                    "Password reset successfully. "
                    "Please log in with your new password."
                )
            },
        )
        self.confirm = confirm_patch.start()
        self.addCleanup(confirm_patch.stop)

    def test_request_requires_write_header(self):
        response = self.client.post(
            "/auth/password-reset/request",
            json={"email": "ahmad@example.com"},
        )

        self.assertEqual(response.status_code, 403)
        self.processor.assert_not_called()

    def test_request_returns_generic_response(self):
        responses = []

        for email in (
            "ahmad@example.com",
            "unknown@example.com",
        ):
            response = self.client.post(
                "/auth/password-reset/request",
                headers=self.headers,
                json={"email": email},
            )

            self.assertEqual(response.status_code, 202)
            self.assertEqual(
                response.headers["cache-control"],
                "no-store",
            )
            responses.append(response.json())

        self.assertEqual(responses[0], responses[1])
        self.assertEqual(set(responses[0]), {"message"})

        # Both addresses are processed through the same router path.
        self.assertEqual(self.processor.call_count, 2)

    def test_request_normalizes_email(self):
        response = self.client.post(
            "/auth/password-reset/request",
            headers=self.headers,
            json={"email": "  AHMAD@example.com  "},
        )

        self.assertEqual(response.status_code, 202)
        self.processor.assert_called_once_with(
            email="ahmad@example.com"
        )

    def test_invalid_email_is_rejected(self):
        response = self.client.post(
            "/auth/password-reset/request",
            headers=self.headers,
            json={"email": "not-an-email"},
        )

        self.assertEqual(response.status_code, 422)
        self.processor.assert_not_called()

    def test_confirmation_requires_write_header(self):
        response = self.client.post(
            "/auth/password-reset/confirm",
            json={
                "token": "A" * 43,
                "new_password": "A valid new password 2026!",
            },
        )

        self.assertEqual(response.status_code, 403)
        self.confirm.assert_not_called()

    def test_successful_confirmation_clears_cookie(self):
        response = self.client.post(
            "/auth/password-reset/confirm",
            headers=self.headers,
            json={
                "token": "A" * 43,
                "new_password": "A valid new password 2026!",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers["cache-control"],
            "no-store",
        )

        cookie = response.headers.get("set-cookie", "")
        self.assertIn(settings.session_cookie_name, cookie)
        self.assertIn("max-age=0", cookie.lower())

        self.confirm.assert_called_once()
        self.assertIs(
            self.confirm.call_args.kwargs["db"],
            self.db,
        )

    def test_invalid_token_does_not_clear_cookie(self):
        self.confirm.side_effect = HTTPException(
            status_code=400,
            detail="Reset link is invalid, expired, or already used",
            headers={"Cache-Control": "no-store"},
        )

        response = self.client.post(
            "/auth/password-reset/confirm",
            headers=self.headers,
            json={
                "token": "A" * 43,
                "new_password": "A valid new password 2026!",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertNotIn("set-cookie", response.headers)
        self.assertEqual(
            response.headers["cache-control"],
            "no-store",
        )

    def test_short_password_is_rejected_before_service(self):
        response = self.client.post(
            "/auth/password-reset/confirm",
            headers=self.headers,
            json={
                "token": "A" * 43,
                "new_password": "short",
            },
        )

        self.assertEqual(response.status_code, 422)
        self.confirm.assert_not_called()


if __name__ == "__main__":
    unittest.main()