import os
import unittest
from contextlib import ExitStack
from datetime import date, datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from config import settings
from database import engine
from security import hash_password

from app.schemas.task_coverage import (
    TaskCoverageCreate,
    TaskCoverageReplacementChange,
)
from app.services import (
    task_coverage,
    coverage_activation,
    coverage_replacement,
    coverage_return,
)
from model import (
    CoverageStatus,
    LeaveRequest,
    LeaveStatus,
    LeaveType,
    OfficeHoliday,
    Project,
    ProjectMembership,
    ProjectStatus,
    Seniority,
    Specialty,
    Task,
    TaskAssignmentHistory,
    TaskCoverage,
    TaskStatus,
    User,
    UserRole,
)


# Monday, November 16, 2026, 10 AM Pakistan time.
START = datetime(2026, 11, 16, 5, tzinfo=timezone.utc)

# Following Monday, 9 AM Pakistan time.
RETURN = datetime(2026, 11, 23, 4, tzinfo=timezone.utc)


class TestClock(datetime):
    current = START

    @classmethod
    def now(cls, tz=None):
        if tz is None:
            return cls.current.replace(tzinfo=None)

        return cls.current.astimezone(tz)


@unittest.skipUnless(
    os.environ.get("RUN_PMS_INTEGRATION") == "1",
    "Set RUN_PMS_INTEGRATION=1 to run database tests",
)
class CoverageWorkflowTests(unittest.TestCase):
    def setUp(self):
        # Refuse to run against the application database.
        if settings.db_name != "office_pms_test":
            raise RuntimeError(
                "These tests require DB_NAME=office_pms_test"
            )

        if settings.app_timezone != "Asia/Karachi":
            raise RuntimeError(
                "These fixtures require APP_TIMEZONE=Asia/Karachi"
            )

        self.connection = engine.connect()
        self.addCleanup(self.connection.close)

        self.outer_transaction = self.connection.begin()
        self.addCleanup(self.rollback_outer_transaction)

        actual_database = self.connection.scalar(
            text("SELECT current_database()")
        )

        if actual_database != "office_pms_test":
            raise RuntimeError("Connected to the wrong database")

        # Service commits release savepoints, not the outer transaction.
        self.db = Session(
            bind=self.connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        self.addCleanup(self.db.close)

        self.patches = ExitStack()
        self.addCleanup(self.patches.close)

        TestClock.current = START

        for module in (
            task_coverage,
            coverage_activation,
            coverage_replacement,
            coverage_return,
        ):
            self.patches.enter_context(
                patch.object(module, "datetime", TestClock)
            )

        # Do not remove or modify existing holiday records.
        holiday_id = self.db.scalar(
            select(OfficeHoliday.id)
            .where(
                OfficeHoliday.holiday_date >= date(2026, 11, 16),
                OfficeHoliday.holiday_date <= date(2026, 11, 23),
            )
            .limit(1)
        )

        if holiday_id is not None:
            self.skipTest(
                "Fixture dates contain an existing office holiday"
            )

        self.create_fixture()

        # Preserve fixture rows across service-level rollbacks.
        # The outer transaction still rolls everything back at cleanup.
        self.db.commit()

    def rollback_outer_transaction(self):
        if self.outer_transaction.is_active:
            self.outer_transaction.rollback()

    def create_fixture(self):
        suffix = uuid4().hex

        self.specialty = Specialty(
            name=f"Coverage frontend {suffix}",
            is_active=True,
        )
        self.other_specialty = Specialty(
            name=f"Coverage backend {suffix}",
            is_active=True,
        )

        self.db.add_all([
            self.specialty,
            self.other_specialty,
        ])
        self.db.flush()

        password_hash = hash_password(
            "Coverage integration test password 2026!"
        )

        def employee(name, seniority, specialty_id):
            return User(
                full_name=name,
                email=f"{name.lower()}-{suffix}@example.com",
                password_hash=password_hash,
                role=UserRole.employee,
                seniority=seniority,
                specialty_id=specialty_id,
                is_active=True,
            )

        self.manager = User(
            full_name="Coverage Test Manager",
            email=f"manager-{suffix}@example.com",
            password_hash=password_hash,
            role=UserRole.admin_manager,
            is_active=True,
        )

        self.owner = employee(
            "Owner",
            Seniority.senior,
            self.specialty.id,
        )
        self.first_replacement = employee(
            "First",
            Seniority.senior,
            self.specialty.id,
        )
        self.second_replacement = employee(
            "Second",
            Seniority.senior,
            self.specialty.id,
        )
        self.junior = employee(
            "Junior",
            Seniority.junior,
            self.specialty.id,
        )
        self.wrong_specialty = employee(
            "Other",
            Seniority.senior,
            self.other_specialty.id,
        )

        self.db.add_all([
            self.manager,
            self.owner,
            self.first_replacement,
            self.second_replacement,
            self.junior,
            self.wrong_specialty,
        ])
        self.db.flush()

        self.project = Project(
            name=f"Coverage test {suffix}",
            start_date=date(2026, 11, 16),
            target_end_date=date(2026, 11, 30),
            status=ProjectStatus.active,
            created_by=self.manager.id,
        )
        self.db.add(self.project)
        self.db.flush()

        for employee_record in (
            self.owner,
            self.first_replacement,
            self.second_replacement,
            self.junior,
            self.wrong_specialty,
        ):
            self.db.add(
                ProjectMembership(
                    project_id=self.project.id,
                    user_id=employee_record.id,
                    assigned_by=self.manager.id,
                    joined_at=START,
                )
            )

        self.main_task = Task(
            project_id=self.project.id,
            title="Build frontend",
            status=TaskStatus.in_progress,
            created_by=self.manager.id,
            due_at=datetime(
                2026, 11, 30, 12, tzinfo=timezone.utc
            ),
        )
        self.db.add(self.main_task)
        self.db.flush()

        self.subtask = Task(
            parent_task_id=self.main_task.id,
            title="Build navigation",
            reviewer_id=self.owner.id,
            status=TaskStatus.in_progress,
            created_by=self.owner.id,
            due_at=datetime(
                2026, 11, 27, 12, tzinfo=timezone.utc
            ),
        )
        self.db.add(self.subtask)
        self.db.flush()

        for task, assignee in (
            (self.main_task, self.owner),
            (self.subtask, self.junior),
        ):
            self.db.add(
                TaskAssignmentHistory(
                    task_id=task.id,
                    sequence_number=1,
                    new_assignee=assignee.id,
                    changed_by=self.manager.id,
                    reason="Initial test assignment",
                    changed_at=START,
                )
            )

        self.leave = LeaveRequest(
            user_id=self.owner.id,
            start_date=date(2026, 11, 16),
            end_date=date(2026, 11, 20),
            leave_type=LeaveType.full_day,
            reason="Integration test leave",
            status=LeaveStatus.approved,
            decided_by=self.manager.id,
            decided_at=START,
        )
        self.db.add(self.leave)
        self.db.flush()

    def schedule(self, replacement_id=None):
        return task_coverage.create_coverage_plan(
            db=self.db,
            task_id=self.main_task.id,
            data=TaskCoverageCreate(
                leave_request_id=self.leave.id,
                replacement_id=(
                    self.first_replacement.id
                    if replacement_id is None
                    else replacement_id
                ),
            ),
            current_manager=self.manager,
        )

    def assignment_owners(self, task_id):
        return list(
            self.db.scalars(
                select(TaskAssignmentHistory.new_assignee)
                .where(TaskAssignmentHistory.task_id == task_id)
                .order_by(TaskAssignmentHistory.sequence_number)
            ).all()
        )

    def test_complete_coverage_cycle(self):
        plan = self.schedule()

        self.assertEqual(plan.status, CoverageStatus.scheduled)
        self.assertEqual(
            self.assignment_owners(self.main_task.id),
            [self.owner.id],
        )

        activated = coverage_activation.activate_coverage(
            db=self.db,
            coverage_id=plan.id,
            current_manager=self.manager,
        )

        self.assertEqual(activated.status, CoverageStatus.active)
        self.db.refresh(self.subtask)
        self.assertEqual(
            self.subtask.reviewer_id,
            self.first_replacement.id,
        )

        changed = coverage_replacement.change_coverage_replacement(
            db=self.db,
            coverage_id=plan.id,
            data=TaskCoverageReplacementChange(
                replacement_id=self.second_replacement.id,
            ),
            current_manager=self.manager,
        )

        self.assertEqual(
            changed.replacement_id,
            self.second_replacement.id,
        )

        self.db.refresh(self.subtask)
        self.assertEqual(
            self.subtask.reviewer_id,
            self.second_replacement.id,
        )

        TestClock.current = RETURN

        returned = coverage_return.return_coverage(
            db=self.db,
            coverage_id=plan.id,
            current_manager=self.manager,
        )

        self.assertEqual(returned.status, CoverageStatus.returned)
        self.assertEqual(returned.actual_return_at, RETURN)

        self.db.refresh(self.subtask)
        self.assertEqual(self.subtask.reviewer_id, self.owner.id)

        # Every previous owner remains in assignment history.
        self.assertEqual(
            self.assignment_owners(self.main_task.id),
            [
                self.owner.id,
                self.first_replacement.id,
                self.second_replacement.id,
                self.owner.id,
            ],
        )

        # Transferring the senior does not reassign junior work.
        self.assertEqual(
            self.assignment_owners(self.subtask.id),
            [self.junior.id],
        )

        self.assertEqual(returned.assigned_by, self.manager.id)
        self.assertEqual(returned.leave_request_id, self.leave.id)
        self.assertEqual(returned.scheduled_return_at, RETURN)

    def test_wrong_specialty_cannot_be_scheduled(self):
        with self.assertRaises(HTTPException) as caught:
            self.schedule(self.wrong_specialty.id)

        self.assertEqual(caught.exception.status_code, 409)
        self.assertIn("specialty", caught.exception.detail.lower())

        coverage_id = self.db.scalar(
            select(TaskCoverage.id)
            .where(TaskCoverage.task_id == self.main_task.id)
        )

        self.assertIsNone(coverage_id)
        self.assertEqual(
            self.assignment_owners(self.main_task.id),
            [self.owner.id],
        )

    def test_activation_rechecks_junior_specialty(self):
        plan = self.schedule()

        # Simulate a profile change after the plan was created.
        self.junior.specialty_id = self.other_specialty.id
        self.db.commit()

        with self.assertRaises(HTTPException) as caught:
            coverage_activation.activate_coverage(
                db=self.db,
                coverage_id=plan.id,
                current_manager=self.manager,
            )

        self.assertEqual(caught.exception.status_code, 409)
        self.assertIn("specialty", caught.exception.detail.lower())

        coverage = self.db.get(TaskCoverage, plan.id)
        self.db.refresh(coverage)
        self.db.refresh(self.subtask)

        self.assertEqual(
            coverage.status,
            CoverageStatus.scheduled,
        )
        self.assertEqual(self.subtask.reviewer_id, self.owner.id)
        self.assertEqual(
            self.assignment_owners(self.main_task.id),
            [self.owner.id],
        )
    def test_wrong_specialty_replacement_is_rejected(self):
        plan = self.schedule()

        coverage_activation.activate_coverage(
            db=self.db,
            coverage_id=plan.id,
            current_manager=self.manager,
        )

        with self.assertRaises(HTTPException) as caught:
            coverage_replacement.change_coverage_replacement(
                db=self.db,
                coverage_id=plan.id,
                data=TaskCoverageReplacementChange(
                    replacement_id=self.wrong_specialty.id,
                ),
                current_manager=self.manager,
            )

        self.assertEqual(caught.exception.status_code, 409)
        self.assertIn("specialty", caught.exception.detail.lower())

        coverage = self.db.get(TaskCoverage, plan.id)
        self.db.refresh(coverage)
        self.db.refresh(self.subtask)

        # Rejection must preserve the current replacement and reviewer.
        self.assertEqual(coverage.status, CoverageStatus.active)
        self.assertEqual(
            coverage.replacement_id,
            self.first_replacement.id,
        )
        self.assertEqual(
            self.subtask.reviewer_id,
            self.first_replacement.id,
        )
        self.assertEqual(
            self.assignment_owners(self.main_task.id),
            [self.owner.id, self.first_replacement.id],
        )

    def test_return_rechecks_junior_specialty(self):
        plan = self.schedule()

        coverage_activation.activate_coverage(
            db=self.db,
            coverage_id=plan.id,
            current_manager=self.manager,
        )

        # Simulate a profile change while coverage is active.
        self.junior.specialty_id = self.other_specialty.id
        self.db.commit()

        TestClock.current = RETURN

        with self.assertRaises(HTTPException) as caught:
            coverage_return.return_coverage(
                db=self.db,
                coverage_id=plan.id,
                current_manager=self.manager,
            )

        self.assertEqual(caught.exception.status_code, 409)
        self.assertIn("specialty", caught.exception.detail.lower())

        coverage = self.db.get(TaskCoverage, plan.id)
        self.db.refresh(coverage)
        self.db.refresh(self.subtask)

        # Failed return must not partially restore ownership or reviews.
        self.assertEqual(coverage.status, CoverageStatus.active)
        self.assertIsNone(coverage.actual_return_at)
        self.assertEqual(
            self.subtask.reviewer_id,
            self.first_replacement.id,
        )
        self.assertEqual(
            self.assignment_owners(self.main_task.id),
            [self.owner.id, self.first_replacement.id],
        )

    def test_completed_work_keeps_replacement_credit(self):
        plan = self.schedule()

        coverage_activation.activate_coverage(
            db=self.db,
            coverage_id=plan.id,
            current_manager=self.manager,
        )

        # Prepare completed records directly.
        # This tests coverage closure, not the task-submission endpoint.
        completed_at = datetime(
            2026, 11, 20, 10,
            tzinfo=timezone.utc,
        )

        self.subtask.status = TaskStatus.done
        self.subtask.completed_at = completed_at

        self.main_task.status = TaskStatus.done
        self.main_task.completed_at = completed_at

        self.db.commit()

        TestClock.current = RETURN

        result = coverage_return.return_coverage(
            db=self.db,
            coverage_id=plan.id,
            current_manager=self.manager,
        )

        self.assertEqual(result.status, CoverageStatus.completed)
        self.assertEqual(result.actual_return_at, RETURN)

        # Closing completed coverage must not add a return assignment.
        self.assertEqual(
            self.assignment_owners(self.main_task.id),
            [self.owner.id, self.first_replacement.id],
        )

        self.db.refresh(self.main_task)
        self.db.refresh(self.subtask)

        self.assertEqual(self.main_task.status, TaskStatus.done)
        self.assertEqual(self.main_task.completed_at, completed_at)
        self.assertEqual(
            self.subtask.reviewer_id,
            self.first_replacement.id,
        )
    def test_manual_reviewer_change_is_preserved(self):
        from fastapi import Response

        from app.schemas.core.task_reviewers import TaskReviewerUpdate
        from app.services.core import task_reviewers

        plan = self.schedule()

        coverage_activation.activate_coverage(
            db=self.db,
            coverage_id=plan.id,
            current_manager=self.manager,
        )

        # Manager deliberately assigns another eligible senior.
        task_reviewers.change_subtask_reviewer(
            task_id=self.subtask.id,
            data=TaskReviewerUpdate(
                reviewer_id=self.second_replacement.id,
                reason="Keep this senior responsible for review",
            ),
            response=Response(),
            current_manager=self.manager,
            db=self.db,
            x_requested_with="office-pms",
        )

        TestClock.current = RETURN

        result = coverage_return.return_coverage(
            db=self.db,
            coverage_id=plan.id,
            current_manager=self.manager,
        )

        self.assertEqual(result.status, CoverageStatus.returned)

        self.db.refresh(self.subtask)

        # Ownership returns, but the manager's reviewer choice stays.
        self.assertEqual(
            self.subtask.reviewer_id,
            self.second_replacement.id,
        )
        self.assertEqual(
            self.assignment_owners(self.main_task.id),
            [
                self.owner.id,
                self.first_replacement.id,
                self.owner.id,
            ],
        )

    def test_return_before_scheduled_time_is_rejected(self):
        from datetime import timedelta

        plan = self.schedule()

        coverage_activation.activate_coverage(
            db=self.db,
            coverage_id=plan.id,
            current_manager=self.manager,
        )

        # One second before the scheduled return.
        TestClock.current = RETURN - timedelta(seconds=1)

        with self.assertRaises(HTTPException) as caught:
            coverage_return.return_coverage(
                db=self.db,
                coverage_id=plan.id,
                current_manager=self.manager,
            )

        self.assertEqual(caught.exception.status_code, 409)
        self.assertIn(
            "return time has not arrived",
            caught.exception.detail.lower(),
        )

        coverage = self.db.get(TaskCoverage, plan.id)
        self.db.refresh(coverage)
        self.db.refresh(self.subtask)

        self.assertEqual(coverage.status, CoverageStatus.active)
        self.assertIsNone(coverage.actual_return_at)
        self.assertEqual(
            self.subtask.reviewer_id,
            self.first_replacement.id,
        )
        self.assertEqual(
            self.assignment_owners(self.main_task.id),
            [self.owner.id, self.first_replacement.id],
        )
if __name__ == "__main__":
    unittest.main()