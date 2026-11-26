import os
import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.schemas.daily_reports import (
    DailyReportDraftCreate,
    ReportEntryInput,
)
from app.services import daily_reports
from app.services import report_entries
from app.services import report_submission
from config import settings
from database import engine
from model import (
    DailyReport,
    Project,
    ProjectMembership,
    ProjectStatus,
    ReportEntry,
    ReportRequirement,
    ReportRevision,
    RequirementState,
    Seniority,
    Specialty,
    Task,
    TaskAssignmentHistory,
    TaskPriority,
    TaskStatus,
    User,
    UserRole,
)
from security import hash_password


# Wednesday, November 11, 2026, noon in Pakistan.
TEST_NOW = datetime(
    2026, 11, 11, 7, 0,
    tzinfo=timezone.utc,
)


class FixedDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        if tz is None:
            return TEST_NOW.replace(tzinfo=None)

        return TEST_NOW.astimezone(tz)


# Normal unit-test discovery skips this integration test.
# Enable it explicitly using RUN_PMS_INTEGRATION=1.
@unittest.skipUnless(
    os.environ.get("RUN_PMS_INTEGRATION") == "1",
    "Set RUN_PMS_INTEGRATION=1 to run PostgreSQL tests",
)
class HistoricalReportWorkflowTests(unittest.TestCase):
    def setUp(self):
        # Guard configuration before opening a connection.
        if settings.db_name != "office_pms_test":
            raise RuntimeError(
                "Integration tests require office_pms_test"
            )

        self.connection = engine.connect()
        self.addCleanup(self.connection.close)

        actual_database = self.connection.execute(
            text("SELECT current_database()")
        ).scalar_one()

        # End the transaction opened by the verification query.
        self.connection.rollback()

        if actual_database != "office_pms_test":
            raise RuntimeError(
                "Connected database is not office_pms_test"
            )

        # Service commits release savepoints, while this outer
        # transaction remains available for test cleanup.
        self.outer_transaction = self.connection.begin()
        self.addCleanup(self.rollback_test_data)

        self.db = Session(
            bind=self.connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        self.addCleanup(self.db.close)

        # Control service time without changing the system clock.
        for module in (
            daily_reports,
            report_entries,
            report_submission,
        ):
            patcher = patch.object(
                module,
                "datetime",
                FixedDateTime,
            )
            patcher.start()
            self.addCleanup(patcher.stop)

        self.create_fixture()

    def rollback_test_data(self):
        if self.outer_transaction.is_active:
            self.outer_transaction.rollback()

    def create_fixture(self):
        suffix = uuid4().hex

        monday_start = datetime(
            2026, 11, 9, 4, 0,
            tzinfo=timezone.utc,
        )

        tuesday_transfer = datetime(
            2026, 11, 10, 4, 0,
            tzinfo=timezone.utc,
        )

        tuesday_archive = datetime(
            2026, 11, 10, 12, 0,
            tzinfo=timezone.utc,
        )

        specialty = Specialty(
            name=f"Integration Frontend {suffix}",
            is_active=True,
        )
        self.db.add(specialty)
        self.db.flush()

        password_hash = hash_password(
            "Integration-test-password-only!"
        )

        self.manager = User(
            full_name="Integration Manager",
            email=f"manager-{suffix}@example.com",
            password_hash=password_hash,
            role=UserRole.admin_manager,
            is_active=True,
            created_at=monday_start,
        )

        self.ahmad = User(
            full_name="Integration Ahmad",
            email=f"ahmad-{suffix}@example.com",
            password_hash=password_hash,
            role=UserRole.employee,
            seniority=Seniority.senior,
            specialty_id=specialty.id,
            is_active=True,
            created_at=monday_start,
        )

        self.yahya = User(
            full_name="Integration Yahya",
            email=f"yahya-{suffix}@example.com",
            password_hash=password_hash,
            role=UserRole.employee,
            seniority=Seniority.senior,
            specialty_id=specialty.id,
            is_active=True,
            created_at=monday_start,
        )

        self.db.add_all([
            self.manager,
            self.ahmad,
            self.yahya,
        ])
        self.db.flush()

        self.project = Project(
            name=f"Historical Reporting Test {suffix}",
            start_date=date(2026, 11, 9),
            target_end_date=date(2026, 11, 13),
            status=ProjectStatus.archived,
            archived_at=tuesday_archive,
            created_by=self.manager.id,
            created_at=monday_start,
        )
        self.db.add(self.project)
        self.db.flush()

        self.db.add_all([
            ProjectMembership(
                project_id=self.project.id,
                user_id=self.ahmad.id,
                assigned_by=self.manager.id,
                joined_at=monday_start,
                left_at=tuesday_transfer,
            ),
            ProjectMembership(
                project_id=self.project.id,
                user_id=self.yahya.id,
                assigned_by=self.manager.id,
                joined_at=monday_start,
                left_at=None,
            ),
        ])

        self.task = Task(
            project_id=self.project.id,
            parent_task_id=None,
            title="Historical frontend task",
            created_by=self.manager.id,
            priority=TaskPriority.medium,
            status=TaskStatus.done,
            due_at=tuesday_archive,
            completed_at=tuesday_archive,
            archived_at=tuesday_archive,
            created_at=monday_start,
        )
        self.db.add(self.task)
        self.db.flush()

        self.db.add_all([
            TaskAssignmentHistory(
                task_id=self.task.id,
                sequence_number=1,
                new_assignee=self.ahmad.id,
                changed_by=self.manager.id,
                reason="Initial assignment",
                changed_at=monday_start,
            ),
            TaskAssignmentHistory(
                task_id=self.task.id,
                sequence_number=2,
                new_assignee=self.yahya.id,
                changed_by=self.manager.id,
                reason="Tuesday reassignment",
                changed_at=tuesday_transfer,
            ),
        ])

        self.requirement = ReportRequirement(
            user_id=self.ahmad.id,
            work_date=date(2026, 11, 9),
            # Monday 4:30 PM Pakistan time.
            due_at=datetime(
                2026, 11, 9, 11, 30,
                tzinfo=timezone.utc,
            ),
            requirement_state=RequirementState.required,
        )
        self.db.add(self.requirement)
        self.db.flush()

    def test_past_report_after_reassignment_and_archival(self):
        # 1. Create Monday's empty draft on Wednesday.
        draft = daily_reports.create_daily_report_draft(
            db=self.db,
            requirement_id=self.requirement.id,
            data=DailyReportDraftCreate(entries=[]),
            current_user=self.ahmad,
        )

        self.assertEqual(
            draft.requirement_id,
            self.requirement.id,
        )
        self.assertIsNone(draft.revision.submitted_at)

        # 2. Add Monday's work despite Tuesday's reassignment,
        # project departure, and project/task archival.
        entry = report_entries.add_my_draft_entry(
            db=self.db,
            revision_id=draft.revision.id,
            data=ReportEntryInput(
                task_id=self.task.id,
                completed_work="Completed the Monday page layout.",
                remaining_work="Tuesday integration was handed to Yahya.",
                blocker_note=None,
            ),
            current_user=self.ahmad,
        )

        self.assertEqual(entry.task_id, self.task.id)
        self.assertEqual(entry.revision_id, draft.revision.id)

        # 3. Submit using the actual submission service.
        result = report_submission.submit_my_daily_report(
            db=self.db,
            revision_id=draft.revision.id,
            current_user=self.ahmad,
        )

        self.assertTrue(result.is_late)
        self.assertEqual(result.submitted_at, TEST_NOW)
        self.assertEqual(result.due_at, self.requirement.due_at)
        self.assertEqual(result.delay_seconds, 156600)

        # 4. A repeated submission preserves the saved result.
        repeated = report_submission.submit_my_daily_report(
            db=self.db,
            revision_id=draft.revision.id,
            current_user=self.ahmad,
        )

        self.assertEqual(
            repeated.model_dump(),
            result.model_dump(),
        )

        # 5. Verify persisted records inside the test transaction.
        saved_report = self.db.get(DailyReport, draft.id)
        saved_revision = self.db.get(
            ReportRevision,
            draft.revision.id,
        )
        saved_entry = self.db.get(ReportEntry, entry.id)

        self.assertEqual(
            saved_report.requirement_id,
            self.requirement.id,
        )
        self.assertEqual(
            saved_revision.submitted_at,
            TEST_NOW,
        )
        self.assertEqual(saved_entry.task_id, self.task.id)

        # Reporting must not restore Ahmad's task ownership.
        latest_owner = self.db.scalar(
            select(TaskAssignmentHistory.new_assignee)
            .where(TaskAssignmentHistory.task_id == self.task.id)
            .order_by(
                TaskAssignmentHistory.sequence_number.desc()
            )
            .limit(1)
        )

        self.assertEqual(latest_owner, self.yahya.id)

        # Reporting must not reopen archived work.
        self.db.refresh(self.project)
        self.db.refresh(self.task)

        self.assertEqual(
            self.project.status,
            ProjectStatus.archived,
        )
        self.assertIsNotNone(self.task.archived_at)


if __name__ == "__main__":
    unittest.main()