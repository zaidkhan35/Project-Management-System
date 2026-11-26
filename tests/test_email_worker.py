import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app.integrations.email import EmailSendError
from app.jobs import email_worker
from app.services.email_job_claims import EmailJobClaim
from app.services.email_job_preparation import PreparedReminderEmail


# ============================================================
# EMAIL WORKER TESTS
#
# All database sessions, SMTP calls, and service calls are mocked.
# These tests never connect to PostgreSQL or send real emails.
# ============================================================

class EmailWorkerTests(unittest.TestCase):
    def mock_worker_attribute(self, name):
        patcher = patch.object(email_worker, name)
        mocked = patcher.start()
        self.addCleanup(patcher.stop)
        return mocked

    def setUp(self):
        self.now = datetime(
            2026, 11, 16, 11, 15,
            tzinfo=timezone.utc,
        )

        self.claim = EmailJobClaim(
            job_id=1,
            attempt_number=1,
            lease_expires_at=self.now + timedelta(minutes=5),
        )

        self.prepared = PreparedReminderEmail(
            job_id=1,
            attempt_number=1,
            lease_expires_at=self.now + timedelta(minutes=5),
            notification_id=10,
            delivery_id=20,
            recipient_email="employee@example.com",
            subject="Daily report reminder",
            body="Please submit your daily report.",
            message_id="<test-1@office-pms.local>",
            deadline_at=self.now + timedelta(minutes=15),
        )

        # Replace the worker's clock only.
        # The computer clock is not changed.
        clock = self.mock_worker_attribute("datetime")
        clock.now.return_value = self.now

        # No real database session can be opened.
        session_factory = self.mock_worker_attribute("SessionLocal")
        self.db = MagicMock()
        session_factory.return_value.__enter__.return_value = self.db

        self.prepare = self.mock_worker_attribute(
            "prepare_claimed_reminder_email"
        )
        self.prepare.return_value = self.prepared

        # No real SMTP function can be called.
        self.send = self.mock_worker_attribute("send_email")
        self.send.return_value = self.prepared.message_id

        self.record = self.mock_worker_attribute(
            "record_email_job_result"
        )
        self.record.return_value = "sent"

        self.recovery = self.mock_worker_attribute(
            "flag_expired_email_jobs"
        )
        self.recovery.return_value = 0

        self.claim_next = self.mock_worker_attribute(
            "claim_next_email_job"
        )

        # Suppress expected error logs during failure tests.
        self.mock_worker_attribute("logger")

    # --------------------------------------------------------
    # Successful sending passes the accepted Message-ID
    # to result recording exactly once.
    # --------------------------------------------------------

    def test_success_records_acceptance_once(self):
        outcome = email_worker.process_claim(self.claim)

        self.assertEqual(outcome, "sent")

        self.send.assert_called_once_with(
            to_email=self.prepared.recipient_email,
            subject=self.prepared.subject,
            body=self.prepared.body,
            message_id=self.prepared.message_id,
        )

        self.record.assert_called_once_with(
            db=self.db,
            prepared=self.prepared,
            message_id=self.prepared.message_id,
            error=None,
        )

    # --------------------------------------------------------
    # Do not contact SMTP when the deadline has passed.
    # --------------------------------------------------------

    def test_deadline_prevents_sending(self):
        self.prepare.return_value = replace(
            self.prepared,
            deadline_at=self.now,
        )
        self.record.return_value = "failed"

        outcome = email_worker.process_claim(self.claim)

        self.assertEqual(outcome, "failed")
        self.send.assert_not_called()
        self.record.assert_called_once()

        error = self.record.call_args.kwargs["error"]

        self.assertIsInstance(error, EmailSendError)
        self.assertFalse(error.retryable)
        self.assertFalse(error.delivery_unknown)

    # --------------------------------------------------------
    # Do not contact SMTP using an expired worker lease.
    # --------------------------------------------------------

    def test_expired_lease_prevents_sending(self):
        self.prepare.return_value = replace(
            self.prepared,
            lease_expires_at=self.now,
        )
        self.record.return_value = "failed"

        outcome = email_worker.process_claim(self.claim)

        self.assertEqual(outcome, "failed")
        self.send.assert_not_called()
        self.record.assert_called_once()

    # --------------------------------------------------------
    # Uncertain delivery is recorded without a second send.
    # --------------------------------------------------------

    def test_unknown_delivery_is_not_immediately_retried(self):
        error = EmailSendError(
            "Delivery status is unknown",
            delivery_unknown=True,
        )

        self.send.side_effect = error
        self.record.return_value = "delivery_unknown"

        outcome = email_worker.process_claim(self.claim)

        self.assertEqual(outcome, "delivery_unknown")
        self.send.assert_called_once()
        self.record.assert_called_once()

        self.assertIs(
            self.record.call_args.kwargs["error"],
            error,
        )
        self.assertIsNone(
            self.record.call_args.kwargs["message_id"]
        )

    # --------------------------------------------------------
    # SMTP acceptance followed by a database failure must
    # never cause an immediate second email.
    # --------------------------------------------------------

    def test_result_save_failure_does_not_resend(self):
        self.record.side_effect = HTTPException(
            status_code=503,
            detail="Simulated database failure",
        )

        outcome = email_worker.process_claim(self.claim)

        self.assertEqual(outcome, "unresolved")
        self.send.assert_called_once()
        self.record.assert_called_once()

    # --------------------------------------------------------
    # A skipped preparation never reaches SMTP.
    # --------------------------------------------------------

    def test_skipped_preparation_does_not_send(self):
        self.prepare.return_value = None

        outcome = email_worker.process_claim(self.claim)

        self.assertEqual(outcome, "skipped")
        self.send.assert_not_called()
        self.record.assert_not_called()

    # --------------------------------------------------------
    # Recovery checks still run when new sending is disabled.
    # --------------------------------------------------------

    def test_recovery_runs_when_email_is_disabled(self):
        disabled_settings = SimpleNamespace(
            email_enabled=False,
            email_worker_batch_size=10,
        )

        with patch.object(
            email_worker,
            "settings",
            disabled_settings,
        ):
            successful = email_worker.run_once()

        self.assertTrue(successful)
        self.recovery.assert_called_once_with(db=self.db)
        self.claim_next.assert_not_called()
        self.send.assert_not_called()


if __name__ == "__main__":
    unittest.main()