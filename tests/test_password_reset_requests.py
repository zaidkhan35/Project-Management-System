import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.services import password_reset_requests as service
from model import PasswordResetToken
from security import hash_password_reset_token


# All database sessions and email sending are mocked.
# No real email is sent.

class PasswordResetRequestTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.raw_token = "A" * 43

        self.user = SimpleNamespace(
            id=7,
            email="ahmad@example.com",
            is_active=True,
            password_hash="existing-password-hash",
        )

        self.db = MagicMock()
        self.audit_db = MagicMock()

        self.request_context = MagicMock()
        self.request_context.__enter__.return_value = self.db

        self.audit_context = MagicMock()
        self.audit_context.__enter__.return_value = self.audit_db

        session_patch = patch.object(service, "SessionLocal")
        self.session_factory = session_patch.start()
        self.addCleanup(session_patch.stop)

        self.session_factory.side_effect = [
            self.request_context,
            self.audit_context,
        ]

        # Eligible account, no previous request, zero requests this hour.
        self.db.scalar.side_effect = [self.user, None, 0]

        settings_patch = patch.object(
            service,
            "settings",
            SimpleNamespace(
                email_enabled=True,
                password_reset_expire_minutes=30,
            ),
        )
        self.settings = settings_patch.start()
        self.addCleanup(settings_patch.stop)

        clock_patch = patch.object(service, "datetime")
        self.clock = clock_patch.start()
        self.clock.now.return_value = self.now
        self.addCleanup(clock_patch.stop)

        token_patch = patch.object(
            service,
            "generate_password_reset_token",
            return_value=self.raw_token,
        )
        token_patch.start()
        self.addCleanup(token_patch.stop)

        link_patch = patch.object(
            service,
            "build_password_reset_link",
            return_value="https://example.com/reset-password#token=test",
        )
        link_patch.start()
        self.addCleanup(link_patch.stop)

        send_patch = patch.object(
            service,
            "send_password_reset_email",
            return_value="<reset-test@example.com>",
        )
        self.sender = send_patch.start()
        self.addCleanup(send_patch.stop)

        # Simulate the database assigning a token ID on flush.
        def assign_token_id():
            for call in self.db.add.call_args_list:
                record = call.args[0]
                if isinstance(record, PasswordResetToken):
                    record.id = 11

        self.db.flush.side_effect = assign_token_id

    def request(self):
        return service.process_password_reset_request(
            "ahmad@example.com"
        )

    def assert_no_token_or_email(self):
        self.db.add.assert_not_called()
        self.sender.assert_not_called()
        self.audit_db.add.assert_not_called()

    def test_unknown_account_does_not_send_email(self):
        self.db.scalar.side_effect = [None]

        self.assertIsNone(self.request())
        self.assert_no_token_or_email()

    def test_disabled_account_does_not_send_email(self):
        self.user.is_active = False
        self.db.scalar.side_effect = [self.user]

        self.request()
        self.assert_no_token_or_email()

    def test_one_minute_cooldown(self):
        self.db.scalar.side_effect = [
            self.user,
            self.now - timedelta(seconds=30),
        ]

        self.request()
        self.assert_no_token_or_email()

    def test_five_requests_per_hour_limit(self):
        self.db.scalar.side_effect = [
            self.user,
            self.now - timedelta(minutes=2),
            5,
        ]

        self.request()
        self.assert_no_token_or_email()

    def test_email_disabled_skips_database(self):
        self.settings.email_enabled = False

        self.request()

        self.session_factory.assert_not_called()
        self.sender.assert_not_called()

    def test_token_is_saved_before_email_is_sent(self):
        def check_send_order(**kwargs):
            self.db.commit.assert_called_once()
            self.request_context.__exit__.assert_called_once()

            self.assertEqual(
                kwargs["recipient_email"],
                self.user.email,
            )
            self.assertEqual(kwargs["raw_token"], self.raw_token)

            return "<reset-test@example.com>"

        self.sender.side_effect = check_send_order

        self.assertIsNone(self.request())

        tokens = [
            call.args[0]
            for call in self.db.add.call_args_list
            if isinstance(call.args[0], PasswordResetToken)
        ]

        self.assertEqual(len(tokens), 1)

        token = tokens[0]

        self.assertEqual(token.user_id, self.user.id)
        self.assertEqual(
            token.token_hash,
            hash_password_reset_token(self.raw_token),
        )
        self.assertNotEqual(token.token_hash, self.raw_token)
        self.assertEqual(
            token.expires_at,
            self.now + timedelta(minutes=30),
        )

        self.sender.assert_called_once()
        self.audit_db.commit.assert_called_once()

        audit = self.audit_db.add.call_args.args[0]
        self.assertEqual(
            audit.action,
            "password_reset_email_result_recorded",
        )
        self.assertEqual(
            audit.change_summary["outcome"],
            "sent",
        )


if __name__ == "__main__":
    unittest.main()