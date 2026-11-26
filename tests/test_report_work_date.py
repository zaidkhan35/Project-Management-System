import unittest
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app.services import report_history
from app.services import report_work_date
from model import RequirementState


# ============================================================
# REPORT WORK-DATE TESTS
#
# Database calls are mocked.
# No real database writes or emails occur.
# ============================================================

class ReportWorkDateTests(unittest.TestCase):
    def setUp(self):
        # Tuesday, November 17, 2026, noon in Pakistan.
        self.now = datetime(
            2026, 11, 17, 7, 0,
            tzinfo=timezone.utc,
        )

        # A missed report for Monday.
        self.requirement = SimpleNamespace(
            user_id=7,
            work_date=date(2026, 11, 16),
            requirement_state=RequirementState.required,
        )

        self.db = MagicMock()

        # No office holiday and no approved leave.
        self.db.scalar.side_effect = [None, None]

        for module in (report_work_date, report_history):
            patcher = patch.object(
                module,
                "settings",
                SimpleNamespace(
                    app_timezone="Asia/Karachi",
                ),
            )
            patcher.start()
            self.addCleanup(patcher.stop)

    def validate(self, *, now=None, employee_id=7):
        return report_work_date.validate_report_work_date(
            db=self.db,
            requirement=self.requirement,
            employee_id=employee_id,
            now=self.now if now is None else now,
        )

    def assert_http_status(self, expected_status, **kwargs):
        with self.assertRaises(HTTPException) as caught:
            self.validate(**kwargs)

        self.assertEqual(
            caught.exception.status_code,
            expected_status,
        )

    # --------------------------------------------------------
    # Eligible dates
    # --------------------------------------------------------

    def test_monday_report_is_allowed_on_tuesday(self):
        self.assertIsNone(self.validate())
        self.assertEqual(self.db.scalar.call_count, 2)

    def test_todays_report_is_allowed(self):
        self.requirement.work_date = date(2026, 11, 17)

        self.assertIsNone(self.validate())

    def test_friday_report_is_allowed_on_saturday(self):
        self.requirement.work_date = date(2026, 11, 20)

        saturday = datetime(
            2026, 11, 21, 7, 0,
            tzinfo=timezone.utc,
        )

        self.assertIsNone(
            self.validate(now=saturday)
        )

    # --------------------------------------------------------
    # Ineligible dates and ownership
    # --------------------------------------------------------

    def test_future_report_is_rejected(self):
        self.requirement.work_date = date(2026, 11, 18)

        self.assert_http_status(409)
        self.db.scalar.assert_not_called()

    def test_weekend_work_date_is_rejected(self):
        self.requirement.work_date = date(2026, 11, 14)

        self.assert_http_status(409)
        self.db.scalar.assert_not_called()

    def test_exempt_requirement_is_rejected(self):
        self.requirement.requirement_state = (
            RequirementState.exempt
        )

        self.assert_http_status(409)
        self.db.scalar.assert_not_called()

    def test_another_employees_requirement_is_hidden(self):
        self.assert_http_status(
            404,
            employee_id=99,
        )

        self.db.scalar.assert_not_called()

    # --------------------------------------------------------
    # Live holiday and leave checks
    # --------------------------------------------------------

    def test_holiday_is_rejected(self):
        self.db.scalar.side_effect = [123]

        self.assert_http_status(409)
        self.assertEqual(self.db.scalar.call_count, 1)

    def test_approved_leave_is_rejected(self):
        self.db.scalar.side_effect = [None, 456]

        self.assert_http_status(409)
        self.assertEqual(self.db.scalar.call_count, 2)

    def test_queries_use_work_date_not_submission_date(self):
        self.validate()

        statements = [
            call.args[0]
            for call in self.db.scalar.call_args_list
        ]

        for statement in statements:
            parameters = statement.compile().params

            date_values = [
                value
                for value in parameters.values()
                if type(value) is date
            ]

            self.assertTrue(date_values)

            for value in date_values:
                self.assertEqual(
                    value,
                    self.requirement.work_date,
                )

    # --------------------------------------------------------
    # Timezone validation
    # --------------------------------------------------------

    def test_naive_current_time_is_rejected(self):
        with self.assertRaises(ValueError):
            self.validate(
                now=self.now.replace(tzinfo=None)
            )

        self.db.scalar.assert_not_called()

    def test_past_checkpoint_is_end_of_pakistan_date(self):
        checkpoint = report_history.get_report_checkpoint(
            date(2026, 11, 16),
            now=self.now,
        )

        self.assertEqual(
            checkpoint,
            datetime(
                2026, 11, 16,
                18, 59, 59, 999999,
                tzinfo=timezone.utc,
            ),
        )

    def test_today_checkpoint_is_current_time(self):
        checkpoint = report_history.get_report_checkpoint(
            date(2026, 11, 17),
            now=self.now,
        )

        self.assertEqual(checkpoint, self.now)

    def test_checkpoint_uses_pakistan_date_near_midnight(self):
        # Monday 8 PM UTC is Tuesday 1 AM in Pakistan.
        now = datetime(
            2026, 11, 16, 20, 0,
            tzinfo=timezone.utc,
        )

        checkpoint = report_history.get_report_checkpoint(
            date(2026, 11, 17),
            now=now,
        )

        self.assertEqual(checkpoint, now)

    def test_future_checkpoint_is_rejected(self):
        with self.assertRaises(ValueError):
            report_history.get_report_checkpoint(
                date(2026, 11, 18),
                now=self.now,
            )


if __name__ == "__main__":
    unittest.main()