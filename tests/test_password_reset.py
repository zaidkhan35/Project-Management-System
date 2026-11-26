import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas.password_reset import PasswordResetConfirm
from app.services import password_reset as service


# Database and password hashing are mocked.
# These tests do not connect to PostgreSQL or send email.

class PasswordResetTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)

        self.data = PasswordResetConfirm(
            token="A" * 43,
            new_password="My new secure password 2026!",
        )

        self.user = SimpleNamespace(
            id=7,
            is_active=True,
            password_hash="old-password-hash",
        )

        self.token = SimpleNamespace(
            id=11,
            user_id=7,
            used_at=None,
            expires_at=self.now + timedelta(minutes=30),
        )

        self.db = MagicMock()

        # Account ID lookup -> locked user -> locked reset token.
        self.db.scalar.side_effect = [
            self.user.id,
            self.user,
            self.token,
        ]

        clock_patch = patch.object(service, "datetime")
        self.clock = clock_patch.start()
        self.clock.now.return_value = self.now
        self.addCleanup(clock_patch.stop)

        hash_patch = patch.object(
            service,
            "hash_password",
            return_value="new-password-hash",
        )
        self.hasher = hash_patch.start()
        self.addCleanup(hash_patch.stop)

    def confirm(self):
        return service.confirm_password_reset(
            db=self.db,
            data=self.data,
        )

    def assert_invalid_reset(self):
        with self.assertRaises(HTTPException) as caught:
            self.confirm()

        self.assertEqual(caught.exception.status_code, 400)
        self.assertEqual(
            caught.exception.detail,
            "Reset link is invalid, expired, or already used",
        )

        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()
        self.db.add.assert_not_called()
        self.db.execute.assert_not_called()

        self.assertEqual(
            self.user.password_hash,
            "old-password-hash",
        )

    def test_valid_token_changes_password_and_is_consumed(self):
        result = self.confirm()

        self.hasher.assert_called_once_with(
            self.data.new_password
        )

        self.assertEqual(
            self.user.password_hash,
            "new-password-hash",
        )
        self.assertEqual(self.token.used_at, self.now)
        self.assertIn(
            "Password reset successfully",
            result["message"],
        )

        # Both invalidation updates must be issued.
        statements = [
            call.args[0]
            for call in self.db.execute.call_args_list
        ]

        self.assertEqual(
            [statement.table.name for statement in statements],
            ["password_reset_tokens", "auth_sessions"],
        )

        for statement in statements:
            self.assertIsNotNone(statement.whereclause)

        audit = self.db.add.call_args.args[0]

        self.assertEqual(
            audit.action,
            "password_reset_completed",
        )
        self.assertEqual(audit.actor_id, self.user.id)

        self.db.commit.assert_called_once()
        self.db.rollback.assert_not_called()

    def test_unknown_token_is_rejected(self):
        self.db.scalar.side_effect = [None]

        self.assert_invalid_reset()
        self.hasher.assert_not_called()

    def test_expired_token_is_rejected(self):
        # Expiry at the exact current time is already expired.
        self.token.expires_at = self.now

        self.assert_invalid_reset()
        self.hasher.assert_not_called()

    def test_used_token_is_rejected(self):
        self.token.used_at = self.now - timedelta(minutes=1)

        self.assert_invalid_reset()
        self.hasher.assert_not_called()

    def test_disabled_account_is_rejected(self):
        self.user.is_active = False

        self.assert_invalid_reset()
        self.hasher.assert_not_called()

    def test_expiry_during_hashing_is_rejected(self):
        self.token.expires_at = self.now + timedelta(seconds=1)

        # First check passes; the post-hashing check fails.
        self.clock.now.side_effect = [
            self.now,
            self.now + timedelta(seconds=2),
        ]

        self.assert_invalid_reset()
        self.hasher.assert_called_once()
        self.assertIsNone(self.token.used_at)

    def test_hashing_failure_rolls_back(self):
        self.hasher.side_effect = RuntimeError(
            "Simulated hashing failure"
        )

        with self.assertRaises(RuntimeError):
            self.confirm()

        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()
        self.db.execute.assert_not_called()
        self.db.add.assert_not_called()

        self.assertEqual(
            self.user.password_hash,
            "old-password-hash",
        )
        self.assertIsNone(self.token.used_at)

    def test_password_whitespace_is_preserved(self):
        password = "  Keep my password spaces  "

        data = PasswordResetConfirm(
            token="A" * 43,
            new_password=password,
        )

        self.assertEqual(data.new_password, password)

    def test_blank_password_is_rejected(self):
        with self.assertRaises(ValidationError):
            PasswordResetConfirm(
                token="A" * 43,
                new_password=" " * 20,
            )


if __name__ == "__main__":
    unittest.main()