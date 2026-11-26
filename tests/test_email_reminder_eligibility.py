import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.services import email_reminder_eligibility as eligibility
from model import RequirementState, UserRole


# ============================================================
# REMINDER ELIGIBILITY TESTS
#
# Database results and settings are mocked.
# No PostgreSQL connection or email sending occurs.
# ============================================================

class ReminderEligibilityTests(unittest.TestCase):
    def setUp(self):
        # Monday, 4:10 PM Pakistan time.
        self.now = datetime(
            2026, 11, 16, 11, 10,
            tzinfo=timezone.utc,
        )

        self.employee = SimpleNamespace(
            id=7,
            is_active=True,
            role=UserRole.employee,
        )

        self.requirement = SimpleNamespace(
            id=1,
            user_id=7,
            work_date=self.now.date(),
            due_at=self.now.replace(minute=30),
            requirement_state=RequirementState.required,
        )

        self.notification = SimpleNamespace(
            recipient_id=7,
            event_type="daily_report_reminder",
            deduplication_key="daily-report-reminder:7:2026-11-16",
            report_id=None,
            read_at=None,
        )

        self.db = MagicMock()

        # Default query results:
        # No holiday, no approved leave, no daily report.
        self.db.scalar.side_effect = [None, None, None]

        settings_patch = patch.object(
            eligibility,
            "settings",
            SimpleNamespace(
                email_enabled=True,
                app_timezone="Asia/Karachi",
            ),
        )

        self.settings = settings_patch.start()
        self.addCleanup(settings_patch.stop)

    def check_reason(self, now=None):
        return eligibility.get_reminder_email_skip_reason(
            db=self.db,
            employee=self.employee,
            requirement=self.requirement,
            notification=self.notification,
            now=self.now if now is None else now,
        )

    # --------------------------------------------------------
    # Time boundaries
    # --------------------------------------------------------

    def test_eligible_at_410_pm(self):
        self.assertIsNone(self.check_reason())

    def test_before_410_pm_is_skipped(self):
        reason = self.check_reason(
            now=self.now - timedelta(seconds=1)
        )

        self.assertEqual(reason, "before_reminder_window")
        self.db.scalar.assert_not_called()

    def test_exactly_430_pm_is_skipped(self):
        reason = self.check_reason(
            now=self.now.replace(minute=30)
        )

        self.assertEqual(reason, "reminder_deadline_passed")
        self.db.scalar.assert_not_called()

    def test_earlier_requirement_deadline_is_respected(self):
        self.requirement.due_at = self.now.replace(minute=20)

        reason = self.check_reason(
            now=self.now.replace(minute=20)
        )

        self.assertEqual(reason, "reminder_deadline_passed")

    # --------------------------------------------------------
    # Exemptions
    # --------------------------------------------------------

    def test_weekend_is_skipped(self):
        saturday = datetime(
            2026, 11, 14, 11, 10,
            tzinfo=timezone.utc,
        )

        self.requirement.work_date = saturday.date()
        self.requirement.due_at = saturday.replace(minute=30)
        self.notification.deduplication_key = (
            "daily-report-reminder:7:2026-11-14"
        )

        self.assertEqual(
            self.check_reason(now=saturday),
            "weekend",
        )

        self.db.scalar.assert_not_called()

    def test_office_holiday_is_skipped(self):
        self.db.scalar.side_effect = [123]

        self.assertEqual(
            self.check_reason(),
            "office_holiday",
        )

    def test_approved_leave_is_skipped(self):
        # No holiday, but an approved leave exists.
        self.db.scalar.side_effect = [None, 456]

        self.assertEqual(
            self.check_reason(),
            "approved_leave",
        )

    def test_exempt_requirement_is_skipped(self):
        self.requirement.requirement_state = RequirementState.exempt

        self.assertEqual(
            self.check_reason(),
            "reporting_exempt",
        )

        self.db.scalar.assert_not_called()

    # --------------------------------------------------------
    # Submission and recipient checks
    # --------------------------------------------------------

    def test_existing_submission_is_skipped(self):
        # No holiday, no leave, report ID 9,
        # and a submitted revision exists.
        self.db.scalar.side_effect = [None, None, 9, 12]

        self.assertEqual(
            self.check_reason(),
            "already_submitted",
        )

    def test_wrong_recipient_is_rejected(self):
        self.notification.recipient_id = 99

        self.assertEqual(
            self.check_reason(),
            "recipient_mismatch",
        )

        self.db.scalar.assert_not_called()

    def test_previous_day_reminder_is_skipped(self):
        self.requirement.work_date = (
            self.now - timedelta(days=1)
        ).date()

        self.notification.deduplication_key = (
            "daily-report-reminder:7:2026-11-15"
        )

        self.assertEqual(
            self.check_reason(),
            "reporting_date_not_today",
        )

        self.db.scalar.assert_not_called()

    # --------------------------------------------------------
    # Configuration and other behavior
    # --------------------------------------------------------

    def test_disabled_email_is_skipped(self):
        self.settings.email_enabled = False

        self.assertEqual(
            self.check_reason(),
            "email_disabled",
        )

        self.db.scalar.assert_not_called()

    def test_reading_in_app_does_not_cancel_email(self):
        self.notification.read_at = self.now

        self.assertIsNone(self.check_reason())

    def test_datetime_without_timezone_is_rejected(self):
        with self.assertRaises(ValueError):
            self.check_reason(
                now=self.now.replace(tzinfo=None)
            )

        self.db.scalar.assert_not_called()


if __name__ == "__main__":
    unittest.main()