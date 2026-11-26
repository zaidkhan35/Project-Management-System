import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi import HTTPException

from app.services.email_job_resolution import resolve_email_job
from app.services.email_job_results import record_email_job_result
from model import JobStatus, UserRole


# Database operations are mocked.
# No database connection, worker, or email sending is performed.

class EmailJobResolutionTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)

        self.manager = SimpleNamespace(
            id=1,
            is_active=True,
            role=UserRole.admin_manager,
        )

        self.job = SimpleNamespace(
            id=10,
            job_type="daily_report_reminder_email",
            attempts=1,
            status=JobStatus.running,
            locked_until=self.now - timedelta(minutes=5),
            next_attempt_at=None,
            completed_at=None,
            payload={
                "notification_id": 20,
                "email_message_id": "<test@example.com>",
                "email_recovery_needed": True,
            },
        )

        self.db = MagicMock()
        self.db.scalar.return_value = self.job

        self.note = (
            "Confirmed the worker has stopped; closed without resending."
        )

    def resolve(self, confirmed=False, attempt=1):
        return resolve_email_job(
            db=self.db,
            job_id=self.job.id,
            expected_attempt_number=attempt,
            resolution_note=self.note,
            current_manager=self.manager,
            worker_stopped_confirmed=confirmed,
        )

    def assert_rejected(self, operation, expected_status=409):
        with self.assertRaises(HTTPException) as caught:
            operation()

        self.assertEqual(
            caught.exception.status_code,
            expected_status,
        )
        self.db.commit.assert_not_called()
        self.db.add.assert_not_called()

    def test_expired_running_job_requires_confirmation(self):
        original_payload = deepcopy(self.job.payload)

        self.assert_rejected(lambda: self.resolve())

        self.db.rollback.assert_called_once()
        self.assertEqual(self.job.status, JobStatus.running)
        self.assertEqual(self.job.payload, original_payload)

    def test_unexpired_job_cannot_be_closed(self):
        self.job.locked_until = self.now + timedelta(hours=1)

        self.assert_rejected(
            lambda: self.resolve(confirmed=True)
        )

        self.assertEqual(self.job.status, JobStatus.running)

    def test_running_job_without_lease_cannot_be_closed(self):
        self.job.locked_until = None

        self.assert_rejected(
            lambda: self.resolve(confirmed=True)
        )

    def test_expired_confirmed_job_is_closed_without_resend(self):
        result = self.resolve(confirmed=True)

        self.assertEqual(result["status"], JobStatus.cancelled)
        self.assertEqual(self.job.status, JobStatus.cancelled)
        self.assertIsNone(self.job.locked_until)
        self.assertIsNone(self.job.next_attempt_at)
        self.assertIsNone(self.job.completed_at)

        self.assertFalse(
            self.job.payload["email_recovery_needed"]
        )
        self.assertEqual(
            self.job.payload["email_last_result"],
            "delivery_unknown",
        )
        self.assertEqual(
            self.job.payload["email_last_result_attempt"],
            1,
        )
        self.assertTrue(
            result["resolution"]["worker_stopped_confirmed"]
        )

        self.db.add.assert_called_once()
        self.db.commit.assert_called_once()

    def test_changed_attempt_is_rejected(self):
        self.assert_rejected(
            lambda: self.resolve(confirmed=True, attempt=2)
        )

        self.assertEqual(self.job.status, JobStatus.running)

    def test_failed_unknown_delivery_needs_no_worker_confirmation(self):
        self.job.status = JobStatus.failed
        self.job.locked_until = None
        self.job.payload.update({
            "email_last_result": "delivery_unknown",
            "email_last_result_attempt": 1,
        })

        result = self.resolve()

        self.assertEqual(result["status"], JobStatus.cancelled)
        self.assertFalse(
            result["resolution"]["worker_stopped_confirmed"]
        )
        self.db.commit.assert_called_once()

    def test_identical_repeat_creates_no_second_audit(self):
        first_result = self.resolve(confirmed=True)
        saved_payload = deepcopy(self.job.payload)

        self.db.reset_mock()

        second_result = self.resolve(confirmed=True)

        self.assertEqual(first_result, second_result)
        self.assertEqual(self.job.payload, saved_payload)
        self.db.add.assert_not_called()
        self.db.commit.assert_called_once()

    def test_different_resolution_note_is_rejected(self):
        self.resolve(confirmed=True)
        saved_payload = deepcopy(self.job.payload)

        self.db.reset_mock()
        self.note = "A different explanation must not overwrite history."

        self.assert_rejected(
            lambda: self.resolve(confirmed=True)
        )

        self.assertEqual(self.job.payload, saved_payload)

    def test_employee_cannot_resolve_job(self):
        self.manager.role = UserRole.employee

        self.assert_rejected(
            lambda: self.resolve(confirmed=True),
            expected_status=403,
        )

        self.db.scalar.assert_not_called()

    def test_delayed_success_cannot_overwrite_manager_closure(self):
        original_lease = self.job.locked_until

        prepared = SimpleNamespace(
            job_id=self.job.id,
            attempt_number=1,
            notification_id=20,
            message_id="<test@example.com>",
            delivery_id=30,
            lease_expires_at=original_lease,
            deadline_at=self.now + timedelta(minutes=10),
        )

        self.resolve(confirmed=True)
        saved_payload = deepcopy(self.job.payload)

        self.db.reset_mock()

        self.assert_rejected(
            lambda: record_email_job_result(
                db=self.db,
                prepared=prepared,
                message_id=prepared.message_id,
            )
        )

        self.assertEqual(self.job.status, JobStatus.cancelled)
        self.assertEqual(self.job.payload, saved_payload)

        # Rejected before reading or changing a delivery attempt.
        self.db.scalar.assert_called_once()
        self.db.rollback.assert_called_once()


if __name__ == "__main__":
    unittest.main()