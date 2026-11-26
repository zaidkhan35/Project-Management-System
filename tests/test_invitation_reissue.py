import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

from app.integrations.email import EmailSendError
from app.services import invitation_reissue as service
from model import AccountInvitation, UserRole


# ============================================================
# INVITATION REISSUE TESTS
#
# Database operations and email sending are mocked.
# No real account is changed and no email is sent.
# ============================================================

class InvitationReissueTests(unittest.TestCase):
    def setUp(self):
        self.manager = SimpleNamespace(
            id=1,
            is_active=True,
            role=UserRole.admin_manager,
        )

        self.user = SimpleNamespace(
            id=7,
            full_name="Test Employee",
            email="employee@example.com",
            is_active=False,
            password_hash=None,
        )

        self.previous_invitation = SimpleNamespace(
            id=12,
            accepted_at=None,
        )

        self.db = MagicMock()
        self.db.scalar.side_effect = [
            self.user,
            self.previous_invitation,
        ]

        # Simulate the ID normally assigned by PostgreSQL.
        self.db.add.side_effect = self.assign_invitation_id

        self.mock_setting = self.patch_attribute(
            "settings",
            SimpleNamespace(
                email_enabled=True,
                invitation_local_testing=False,
                invitation_expire_hours=24,
            ),
        )

        self.mock_link = self.patch_attribute(
            "build_invitation_link"
        )
        self.mock_link.return_value = (
            "https://office.example/accept-invitation#token=test"
        )

        self.mock_send = self.patch_attribute(
            "send_account_invitation_email"
        )
        self.mock_send.return_value = "<test@office-pms.local>"

        self.mock_token = self.patch_attribute(
            "generate_session_token"
        )
        self.mock_token.return_value = "a" * 43

        self.mock_hash = self.patch_attribute(
            "hash_session_token"
        )
        self.mock_hash.return_value = "test-token-hash"

        self.patch_attribute("logger")

    def patch_attribute(self, name, *args):
        patcher = patch.object(service, name, *args)
        mocked = patcher.start()
        self.addCleanup(patcher.stop)
        return mocked

    def assign_invitation_id(self, record):
        if isinstance(record, AccountInvitation):
            record.id = 13

    def reissue(self):
        return service.reissue_account_invitation(
            db=self.db,
            user_id=7,
            expected_invitation_id=12,
            current_manager=self.manager,
        )

    # --------------------------------------------------------
    # Successful replacement
    # --------------------------------------------------------

    def test_success_creates_replacement_and_hides_token(self):
        result = self.reissue()

        self.assertEqual(result.id, 13)
        self.assertEqual(result.user_id, 7)
        self.assertEqual(result.email_delivery, "sent")
        self.assertIsNone(result.token)

        # An update is issued to revoke old unused invitations.
        self.db.execute.assert_called_once()

        self.mock_send.assert_called_once_with(
            recipient_email="employee@example.com",
            recipient_name="Test Employee",
            raw_token="a" * 43,
            expires_at=result.expires_at,
        )

        # First commit saves the replacement.
        # Second commit saves the delivery audit.
        self.assertEqual(self.db.commit.call_count, 2)
        self.db.rollback.assert_not_called()

    # --------------------------------------------------------
    # Stale requests and configured accounts
    # --------------------------------------------------------

    def test_stale_invitation_id_does_not_send_email(self):
        self.previous_invitation.id = 14

        with self.assertRaises(HTTPException) as raised:
            self.reissue()

        self.assertEqual(raised.exception.status_code, 409)
        self.db.execute.assert_not_called()
        self.db.commit.assert_not_called()
        self.db.rollback.assert_called_once()
        self.mock_send.assert_not_called()

    def test_activated_account_cannot_receive_reissue(self):
        self.user.is_active = True

        with self.assertRaises(HTTPException) as raised:
            self.reissue()

        self.assertEqual(raised.exception.status_code, 409)
        self.db.execute.assert_not_called()
        self.db.commit.assert_not_called()
        self.mock_send.assert_not_called()

    def test_employee_cannot_reissue_invitation(self):
        self.manager.role = UserRole.employee

        with self.assertRaises(HTTPException) as raised:
            self.reissue()

        self.assertEqual(raised.exception.status_code, 403)
        self.db.scalar.assert_not_called()
        self.mock_send.assert_not_called()

    # --------------------------------------------------------
    # Sending failures must preserve the saved invitation
    # --------------------------------------------------------

    def test_email_failure_returns_created_invitation(self):
        self.mock_send.side_effect = EmailSendError(
            "Temporary SMTP failure",
            retryable=True,
        )

        result = self.reissue()

        self.assertEqual(result.id, 13)
        self.assertEqual(result.email_delivery, "failed")
        self.assertIsNone(result.token)

        # No immediate resend, even for retryable failures.
        self.mock_send.assert_called_once()
        self.assertEqual(self.db.commit.call_count, 2)
        self.db.rollback.assert_not_called()

    def test_unknown_delivery_is_reported_without_resending(self):
        self.mock_send.side_effect = EmailSendError(
            "Connection lost during sending",
            delivery_unknown=True,
        )

        result = self.reissue()

        self.assertEqual(result.id, 13)
        self.assertEqual(
            result.email_delivery,
            "delivery_unknown",
        )

        self.mock_send.assert_called_once()
        self.assertEqual(self.db.commit.call_count, 2)

    # --------------------------------------------------------
    # Database failure before creation prevents sending
    # --------------------------------------------------------

    def test_database_failure_prevents_email(self):
        self.db.scalar.side_effect = SQLAlchemyError(
            "Simulated database failure"
        )

        with self.assertRaises(HTTPException) as raised:
            self.reissue()

        self.assertEqual(raised.exception.status_code, 503)
        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()
        self.mock_send.assert_not_called()


if __name__ == "__main__":
    unittest.main()