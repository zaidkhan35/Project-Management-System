import os
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from config import settings
from database import engine
from security import hash_password
from app.schemas.core.tasks import TaskDetailsUpdate
from app.services.core.task_details import update_task_details
from model import (
    AuditEvent,
    Project,
    ProjectStatus,
    Seniority,
    Specialty,
    Task,
    TaskAssignmentHistory,
    TaskPriority,
    TaskStatus,
    User,
    UserRole,
)


@unittest.skipUnless(
    os.environ.get("RUN_PMS_INTEGRATION") == "1",
    "Set RUN_PMS_INTEGRATION=1 to run database tests",
)
class TaskDetailsDatabaseTests(unittest.TestCase):
    def setUp(self):
        if settings.db_name != "office_pms_test":
            raise RuntimeError("Use DB_NAME=office_pms_test")

        self.connection = engine.connect()
        self.addCleanup(self.connection.close)

        self.transaction = self.connection.begin()
        self.addCleanup(self.rollback_transaction)

        if self.connection.scalar(
            text("SELECT current_database()")
        ) != "office_pms_test":
            raise RuntimeError("Connected to the wrong database")

        self.db = Session(
            bind=self.connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        self.addCleanup(self.db.close)

        self.now = datetime.now(timezone.utc)
        suffix = uuid4().hex

        specialty = Specialty(
            name=f"Task editing test {suffix}",
            is_active=True,
        )
        self.db.add(specialty)
        self.db.flush()

        password_hash = hash_password(
            "Task details integration test password!"
        )

        self.manager = User(
            full_name="Task Test Manager",
            email=f"manager-{suffix}@example.com",
            password_hash=password_hash,
            role=UserRole.admin_manager,
            is_active=True,
        )
        self.employee = User(
            full_name="Task Test Senior",
            email=f"senior-{suffix}@example.com",
            password_hash=password_hash,
            role=UserRole.employee,
            seniority=Seniority.senior,
            specialty_id=specialty.id,
            is_active=True,
        )

        self.db.add_all([self.manager, self.employee])
        self.db.flush()

        self.project = Project(
            name=f"Task editing project {suffix}",
            start_date=self.now.date(),
            target_end_date=(self.now + timedelta(days=10)).date(),
            status=ProjectStatus.active,
            created_by=self.manager.id,
        )
        self.db.add(self.project)
        self.db.flush()

        self.task = Task(
            project_id=self.project.id,
            title="Original title",
            description="Original description",
            priority=TaskPriority.medium,
            status=TaskStatus.in_progress,
            due_at=self.now + timedelta(days=5),
            created_by=self.manager.id,
        )
        self.db.add(self.task)
        self.db.flush()

        self.assignment = TaskAssignmentHistory(
            task_id=self.task.id,
            sequence_number=1,
            new_assignee=self.employee.id,
            changed_by=self.manager.id,
            reason="Initial test assignment",
            changed_at=self.now,
        )
        self.db.add(self.assignment)

        # Service commits release savepoints.
        # Cleanup still rolls back the outer transaction.
        self.db.commit()

    def rollback_transaction(self):
        if self.transaction.is_active:
            self.transaction.rollback()

    def update(self, **changes):
        values = {
            "title": self.task.title,
            "description": self.task.description,
            "priority": self.task.priority,
            "due_at": self.task.due_at,
            "reason": "Manager clarified the task requirements",
        }
        values.update(changes)

        return update_task_details(
            db=self.db,
            task_id=self.task.id,
            data=TaskDetailsUpdate(**values),
            current_manager=self.manager,
        )

    def audit_records(self):
        return list(
            self.db.scalars(
                select(AuditEvent).where(
                    AuditEvent.record_type == "task",
                    AuditEvent.record_id == self.task.id,
                    AuditEvent.action == "task_details_updated",
                )
            ).all()
        )

    def test_edit_persists_without_reassigning_task(self):
        self.update(
            title="Updated title",
            description=None,
        )

        self.db.refresh(self.task)

        self.assertEqual(self.task.title, "Updated title")
        self.assertIsNone(self.task.description)
        self.assertEqual(self.task.status, TaskStatus.in_progress)

        assignments = list(
            self.db.scalars(
                select(TaskAssignmentHistory).where(
                    TaskAssignmentHistory.task_id == self.task.id
                )
            ).all()
        )

        self.assertEqual(len(assignments), 1)
        self.assertEqual(assignments[0].id, self.assignment.id)
        self.assertEqual(
            assignments[0].new_assignee,
            self.employee.id,
        )

        audits = self.audit_records()
        self.assertEqual(len(audits), 1)
        self.assertEqual(
            audits[0].change_summary["changes"]["title"],
            {"before": "Original title", "after": "Updated title"},
        )

        # Identical details must not create a duplicate audit.
        self.update()
        self.assertEqual(len(self.audit_records()), 1)

    def test_conflicting_child_deadline_prevents_all_changes(self):
        child = Task(
            parent_task_id=self.task.id,
            title="Existing child",
            status=TaskStatus.todo,
            due_at=self.now + timedelta(days=4),
            created_by=self.manager.id,
        )
        self.db.add(child)
        self.db.commit()

        original_due_at = self.task.due_at

        with self.assertRaises(HTTPException) as caught:
            self.update(
                title="This title must not be saved",
                due_at=self.now + timedelta(days=2),
            )

        self.assertEqual(caught.exception.status_code, 409)

        self.db.refresh(self.task)

        self.assertEqual(self.task.title, "Original title")
        self.assertEqual(self.task.due_at, original_due_at)
        self.assertEqual(self.audit_records(), [])


if __name__ == "__main__":
    unittest.main()