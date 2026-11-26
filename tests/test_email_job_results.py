import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

from app.integrations.email import EmailSendError
from app.services import email_job_results as results
from app.services.email_job_preparation import PreparedReminderEmail
from model import DeliveryStatus, JobStatus


# ============================================================
# EMAIL RESULT TESTS
#
# Tests the real result-recording function with a mocked
# database session and a fixed clock.
#
# No database connection or email sending occurs.
# ============================================================

class EmailJobResultTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(
            2026, 11, 16, 11, 15,
            tzinfo=timezone.utc,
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

        self.job = SimpleNamespace(
            id=1,
            job_type="daily_report_reminder_email",
            attempts=1,
            status=JobStatus.running,
            locked_until=self.prepared.lease_expires_at,
            next_attempt_at=None,
            completed_at=None,
            payload={
                "notification_id":10,
                "requirement_id":30,
                "email_message_id":self.prepared.message_id,
            },
        )

        self.delivery = SimpleNamespace(
            id=20,
            status=DeliveryStatus.pending,
            provider_reference=None,
            error_summary=None,
        )

        self.db = MagicMock()
        self.reset_query_results()

        settings_patch = patch.object(
            results,
            "settings",
            SimpleNamespace(
                email_enabled=True,
                email_retry_base_seconds=60,
                email_max_attempts=3,
            ),
        )
        self.settings = settings_patch.start()
        self.addCleanup(settings_patch.stop)

        clock_patch = patch.object(results, "datetime")
        self.clock = clock_patch.start()
        self.clock.now.return_value = self.now
        self.addCleanup(clock_patch.stop)

        logger_patch = patch.object(results, "logger")
        logger_patch.start()
        self.addCleanup(logger_patch.stop)

    def reset_query_results(self):
        self.db.scalar.side_effect = [
            self.job,
            self.delivery,
        ]

    def record_success(self):
        return results.record_email_job_result(
            db=self.db,
            prepared=self.prepared,
            message_id=self.prepared.message_id,
        )

    def record_error(self, error):
        return results.record_email_job_result(
            db=self.db,
            prepared=self.prepared,
            error=error,
        )

    # --------------------------------------------------------
    # Successful SMTP acceptance
    # --------------------------------------------------------

    def test_success_completes_job_and_clears_recovery_flag(self):
        self.job.payload["email_recovery_needed"] = True

        outcome = self.record_success()

        self.assertEqual(outcome, "sent")
        self.assertEqual(self.job.status, JobStatus.completed)
        self.assertEqual(self.job.completed_at, self.now)
        self.assertIsNone(self.job.locked_until)
        self.assertIsNone(self.job.next_attempt_at)

        self.assertEqual(
            self.delivery.status,
            DeliveryStatus.sent,
        )
        self.assertEqual(
            self.delivery.provider_reference,
            self.prepared.message_id,
        )
        self.assertIsNone(self.delivery.error_summary)
        self.assertFalse(
            self.job.payload["email_recovery_needed"]
        )

        self.db.add.assert_called_once()
        self.db.commit.assert_called_once()
        self.db.rollback.assert_not_called()

    # --------------------------------------------------------
    # Retry rules
    # --------------------------------------------------------

    def test_temporary_failure_schedules_retry(self):
        outcome = self.record_error(
            EmailSendError(
                "Temporary SMTP connection failure",
                retryable=True,
            )
        )

        self.assertEqual(outcome, "retry_scheduled")
        self.assertEqual(self.job.status, JobStatus.pending)
        self.assertEqual(
            self.job.next_attempt_at,
            self.now + timedelta(seconds=60),
        )
        self.assertIsNone(self.job.locked_until)
        self.assertIsNone(self.job.completed_at)
        self.assertEqual(
            self.delivery.status,
            DeliveryStatus.failed,
        )
        self.assertFalse(
            self.job.payload["email_recovery_needed"]
        )

        self.db.commit.assert_called_once()

    def test_attempt_limit_prevents_retry(self):
        # The current first attempt is also the maximum allowed.
        self.settings.email_max_attempts = 1

        outcome = self.record_error(
            EmailSendError(
                "Temporary SMTP connection failure",
                retryable=True,
            )
        )

        self.assertEqual(outcome, "failed")
        self.assertEqual(self.job.status, JobStatus.failed)
        self.assertIsNone(self.job.next_attempt_at)

    def test_retry_exactly_at_deadline_is_not_scheduled(self):
        # Retry delay is 60 seconds. Set the recording time
        # so that the proposed retry equals the deadline.
        self.clock.now.return_value = (
            self.prepared.deadline_at - timedelta(seconds=60)
        )

        outcome = self.record_error(
            EmailSendError(
                "Temporary SMTP connection failure",
                retryable=True,
            )
        )

        self.assertEqual(outcome, "failed")
        self.assertEqual(self.job.status, JobStatus.failed)
        self.assertIsNone(self.job.next_attempt_at)

    def test_permanent_failure_is_not_retried(self):
        outcome = self.record_error(
            EmailSendError(
                "SMTP authentication failed",
                retryable=False,
            )
        )

        self.assertEqual(outcome, "failed")
        self.assertEqual(self.job.status, JobStatus.failed)
        self.assertIsNone(self.job.next_attempt_at)

    # --------------------------------------------------------
    # Unknown delivery must never trigger an automatic retry
    # --------------------------------------------------------

    def test_unknown_delivery_overrides_retryable_flag(self):
        outcome = self.record_error(
            EmailSendError(
                "Connection lost during sending",
                retryable=True,
                delivery_unknown=True,
            )
        )

        self.assertEqual(outcome, "delivery_unknown")
        self.assertEqual(self.job.status, JobStatus.failed)
        self.assertIsNone(self.job.next_attempt_at)
        self.assertTrue(
            self.job.payload["email_recovery_needed"]
        )
        self.assertIn(
            "manual review required",
            self.delivery.error_summary,
        )

    # --------------------------------------------------------
    # Repeated calls and conflicting claims
    # --------------------------------------------------------

    def test_repeated_result_does_not_duplicate_audit_or_retry(self):
        error = EmailSendError(
            "Temporary SMTP connection failure",
            retryable=True,
        )

        first_outcome = self.record_error(error)
        original_retry_at = self.job.next_attempt_at

        # Simulate the same result being recorded again later.
        self.clock.now.return_value = (
            self.now + timedelta(seconds=20)
        )
        self.reset_query_results()

        second_outcome = self.record_error(error)

        self.assertEqual(first_outcome, "retry_scheduled")
        self.assertEqual(second_outcome, first_outcome)
        self.assertEqual(
            self.job.next_attempt_at,
            original_retry_at,
        )

        # Only the first call adds an audit record.
        self.db.add.assert_called_once()
        self.assertEqual(self.db.commit.call_count, 2)

    def test_changed_lease_rejects_result(self):
        self.job.locked_until = (
            self.prepared.lease_expires_at
            + timedelta(seconds=1)
        )

        with self.assertRaises(HTTPException) as raised:
            self.record_success()

        self.assertEqual(raised.exception.status_code, 409)
        self.assertEqual(
            self.delivery.status,
            DeliveryStatus.pending,
        )
        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()
        self.db.add.assert_not_called()

    # --------------------------------------------------------
    # Database failure
    # --------------------------------------------------------

    def test_database_failure_rolls_back(self):
        self.db.scalar.side_effect = SQLAlchemyError(
            "Simulated database failure"
        )

        with self.assertRaises(HTTPException) as raised:
            self.record_success()

        self.assertEqual(raised.exception.status_code, 503)
        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()