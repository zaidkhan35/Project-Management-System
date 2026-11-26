import unittest
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from app.services import report_history


# ============================================================
# ARCHIVE-DATE ELIGIBILITY TESTS
#
# Current rule:
# Report work date must be BEFORE the archive date.
# Dates are compared in the office timezone.
# ============================================================

class ReportArchiveTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(
            report_history,
            "settings",
            SimpleNamespace(
                app_timezone="Asia/Karachi",
            ),
        )

        patcher.start()
        self.addCleanup(patcher.stop)

        # Tuesday, November 17, noon in Pakistan.
        self.archived_at = datetime(
            2026, 11, 17, 7, 0,
            tzinfo=timezone.utc,
        )

    def test_work_before_archive_date_is_allowed(self):
        self.assertTrue(
            report_history.report_predates_archive(
                date(2026, 11, 16),
                self.archived_at,
            )
        )

    def test_work_on_archive_date_is_rejected(self):
        self.assertFalse(
            report_history.report_predates_archive(
                date(2026, 11, 17),
                self.archived_at,
            )
        )

    def test_work_after_archive_date_is_rejected(self):
        self.assertFalse(
            report_history.report_predates_archive(
                date(2026, 11, 18),
                self.archived_at,
            )
        )

    def test_missing_work_date_is_rejected(self):
        self.assertFalse(
            report_history.report_predates_archive(
                None,
                self.archived_at,
            )
        )

    def test_missing_archive_timestamp_is_rejected(self):
        self.assertFalse(
            report_history.report_predates_archive(
                date(2026, 11, 16),
                None,
            )
        )

    def test_naive_archive_timestamp_is_rejected(self):
        with self.assertRaises(ValueError):
            report_history.report_predates_archive(
                date(2026, 11, 16),
                self.archived_at.replace(tzinfo=None),
            )

    def test_archive_date_uses_pakistan_timezone(self):
        # Monday 8 PM UTC = Tuesday 1 AM in Pakistan.
        archived_at = datetime(
            2026, 11, 16, 20, 0,
            tzinfo=timezone.utc,
        )

        self.assertTrue(
            report_history.report_predates_archive(
                date(2026, 11, 16),
                archived_at,
            )
        )

        self.assertFalse(
            report_history.report_predates_archive(
                date(2026, 11, 17),
                archived_at,
            )
        )

    def test_archive_exactly_at_local_midnight(self):
        # Monday 7 PM UTC = Tuesday midnight in Pakistan.
        archived_at = datetime(
            2026, 11, 16, 19, 0,
            tzinfo=timezone.utc,
        )

        self.assertTrue(
            report_history.report_predates_archive(
                date(2026, 11, 16),
                archived_at,
            )
        )

        self.assertFalse(
            report_history.report_predates_archive(
                date(2026, 11, 17),
                archived_at,
            )
        )


if __name__ == "__main__":
    unittest.main()