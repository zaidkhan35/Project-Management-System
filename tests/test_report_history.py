import unittest
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.services import report_history


# ============================================================
# HISTORICAL REPORT OWNERSHIP TESTS
#
# Uses a temporary in-memory SQLite database.
# Creates only the columns queried by these helpers.
#
# Does not use the application's PostgreSQL engine.
# Does not test production foreign keys or row locking.
# ============================================================

class ReportHistoryTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            poolclass=StaticPool,
        )

        self.addCleanup(self.engine.dispose)

        with self.engine.begin() as connection:
            connection.execute(
                text(
                    """
                    CREATE TABLE task_assignment_history (
                        id INTEGER PRIMARY KEY,
                        task_id INTEGER NOT NULL,
                        sequence_number INTEGER NOT NULL,
                        new_assignee INTEGER NOT NULL,
                        changed_at DATETIME NOT NULL
                    )
                    """
                )
            )

            connection.execute(
                text(
                    """
                    CREATE TABLE project_memberships (
                        id INTEGER PRIMARY KEY,
                        project_id INTEGER NOT NULL,
                        user_id INTEGER NOT NULL,
                        joined_at DATETIME NOT NULL,
                        left_at DATETIME
                    )
                    """
                )
            )

        self.db = Session(self.engine)
        self.addCleanup(self.db.close)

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
        self.now = datetime(
            2026, 11, 17, 7, 0,
            tzinfo=timezone.utc,
        )

    # --------------------------------------------------------
    # TEST DATA HELPERS
    # SQLite fixtures store UTC timestamps without offsets.
    # --------------------------------------------------------

    @staticmethod
    def timestamp(value):
        return value.astimezone(timezone.utc).replace(
            tzinfo=None
        ).strftime("%Y-%m-%d %H:%M:%S.%f")

    def add_assignment(self, sequence, employee_id, changed_at):
        self.db.execute(
            text(
                """
                INSERT INTO task_assignment_history (
                    task_id,
                    sequence_number,
                    new_assignee,
                    changed_at
                )
                VALUES (
                    :task_id,
                    :sequence,
                    :employee_id,
                    :changed_at
                )
                """
            ),
            {
                "task_id": 100,
                "sequence": sequence,
                "employee_id": employee_id,
                "changed_at": self.timestamp(changed_at),
            },
        )

    def add_membership(self, joined_at, left_at=None):
        self.db.execute(
            text(
                """
                INSERT INTO project_memberships (
                    project_id,
                    user_id,
                    joined_at,
                    left_at
                )
                VALUES (
                    :project_id,
                    :user_id,
                    :joined_at,
                    :left_at
                )
                """
            ),
            {
                "project_id": 10,
                "user_id": 7,
                "joined_at": self.timestamp(joined_at),
                "left_at": (
                    self.timestamp(left_at)
                    if left_at is not None
                    else None
                ),
            },
        )

    def checkpoint(self, work_date):
        return report_history.get_report_checkpoint(
            work_date,
            now=self.now,
        )

    def owner_at(self, checkpoint):
        return report_history.get_task_owner_at(
            db=self.db,
            task_id=100,
            checkpoint=checkpoint,
        )

    def member_at(self, checkpoint):
        return report_history.was_project_member_at(
            db=self.db,
            project_id=10,
            user_id=7,
            checkpoint=checkpoint,
        )

    # --------------------------------------------------------
    # TASK OWNERSHIP
    # Employee 7 = Ahmad; employee 8 = Yahya.
    # --------------------------------------------------------

    def test_tuesday_transfer_preserves_monday_owner(self):
        self.add_assignment(
            1,
            7,
            datetime(2026, 11, 16, 4, tzinfo=timezone.utc),
        )

        self.add_assignment(
            2,
            8,
            datetime(2026, 11, 17, 4, tzinfo=timezone.utc),
        )

        self.assertEqual(
            self.owner_at(self.checkpoint(date(2026, 11, 16))),
            7,
        )

        self.assertEqual(
            self.owner_at(self.checkpoint(date(2026, 11, 17))),
            8,
        )

    def test_task_not_yet_assigned_has_no_owner(self):
        self.add_assignment(
            1,
            8,
            datetime(2026, 11, 17, 4, tzinfo=timezone.utc),
        )

        self.assertIsNone(
            self.owner_at(self.checkpoint(date(2026, 11, 16)))
        )

    def test_final_owner_on_past_date_is_selected(self):
        self.add_assignment(
            1,
            7,
            datetime(2026, 11, 16, 4, tzinfo=timezone.utc),
        )

        self.add_assignment(
            2,
            8,
            datetime(2026, 11, 16, 10, tzinfo=timezone.utc),
        )

        self.assertEqual(
            self.owner_at(self.checkpoint(date(2026, 11, 16))),
            8,
        )

    def test_assignment_at_next_local_midnight_is_excluded(self):
        self.add_assignment(
            1,
            7,
            datetime(2026, 11, 16, 4, tzinfo=timezone.utc),
        )

        # Tuesday midnight in Pakistan.
        self.add_assignment(
            2,
            8,
            datetime(2026, 11, 16, 19, tzinfo=timezone.utc),
        )

        self.assertEqual(
            self.owner_at(self.checkpoint(date(2026, 11, 16))),
            7,
        )

    def test_assignment_exactly_at_checkpoint_is_included(self):
        self.add_assignment(1, 7, self.now)

        self.assertEqual(self.owner_at(self.now), 7)

    def test_future_assignment_does_not_change_current_owner(self):
        self.add_assignment(
            1,
            7,
            datetime(2026, 11, 17, 4, tzinfo=timezone.utc),
        )

        self.add_assignment(
            2,
            8,
            datetime(2026, 11, 17, 8, tzinfo=timezone.utc),
        )

        self.assertEqual(self.owner_at(self.now), 7)

    # --------------------------------------------------------
    # PROJECT MEMBERSHIP
    # --------------------------------------------------------

    def test_leaving_tuesday_preserves_monday_membership(self):
        self.add_membership(
            joined_at=datetime(
                2026, 11, 16, 4,
                tzinfo=timezone.utc,
            ),
            left_at=datetime(
                2026, 11, 17, 4,
                tzinfo=timezone.utc,
            ),
        )

        self.assertTrue(
            self.member_at(self.checkpoint(date(2026, 11, 16)))
        )

        self.assertFalse(
            self.member_at(self.checkpoint(date(2026, 11, 17)))
        )

    def test_joining_later_does_not_grant_past_membership(self):
        self.add_membership(
            joined_at=datetime(
                2026, 11, 17, 4,
                tzinfo=timezone.utc,
            ),
        )

        self.assertFalse(
            self.member_at(self.checkpoint(date(2026, 11, 16)))
        )

    def test_joining_exactly_at_checkpoint_is_included(self):
        self.add_membership(joined_at=self.now)

        self.assertTrue(self.member_at(self.now))

    def test_leaving_exactly_at_checkpoint_is_excluded(self):
        self.add_membership(
            joined_at=datetime(
                2026, 11, 16, 4,
                tzinfo=timezone.utc,
            ),
            left_at=self.now,
        )

        self.assertFalse(self.member_at(self.now))

    def test_missing_membership_returns_false(self):
        self.assertFalse(self.member_at(self.now))

    def test_other_employee_does_not_receive_membership(self):
        self.add_membership(
            joined_at=datetime(
                2026, 11, 16, 4,
                tzinfo=timezone.utc,
            ),
        )

        self.assertFalse(
            report_history.was_project_member_at(
                db=self.db,
                project_id=10,
                user_id=99,
                checkpoint=self.now,
            )
        )


if __name__ == "__main__":
    unittest.main()