import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app.schemas.core.tasks import TaskDetailsUpdate
from app.services.core import task_details as service
from model import ProjectStatus, TaskPriority, TaskStatus, UserRole


# Database operations are mocked.
# No PostgreSQL connection or real task changes occur.

class TaskDetailsTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)

        self.manager = SimpleNamespace(
            id=1,
            is_active=True,
            role=UserRole.admin_manager,
        )

        self.project = SimpleNamespace(
            id=5,
            status=ProjectStatus.active,
            archived_at=None,
        )

        self.task = SimpleNamespace(
            id=10,
            project_id=5,
            parent_task_id=None,
            title="Original task",
            description="Original description",
            priority=TaskPriority.medium,
            status=TaskStatus.in_progress,
            due_at=self.now + timedelta(days=5),
            archived_at=None,
            updated_at=self.now - timedelta(days=1),
        )

        self.db = MagicMock()
        self.db.execute.return_value.first.return_value = (
            SimpleNamespace(
                project_id=5,
                parent_task_id=None,
            )
        )

        self.db.scalar.side_effect = [
            self.project,
            self.task,
        ]

        clock_patch = patch.object(service, "datetime")
        self.clock = clock_patch.start()
        self.clock.now.return_value = self.now
        self.addCleanup(clock_patch.stop)

    def make_data(self, **changes):
        values = {
            "title": self.task.title,
            "description": self.task.description,
            "priority": self.task.priority,
            "due_at": self.task.due_at,
            "reason": "Manager updated the task requirements",
        }
        values.update(changes)
        return TaskDetailsUpdate(**values)

    def update(self, data):
        return service.update_task_details(
            db=self.db,
            task_id=self.task.id,
            data=data,
            current_manager=self.manager,
        )

    def assert_rejected(self, data, status=409):
        with self.assertRaises(HTTPException) as caught:
            self.update(data)

        self.assertEqual(caught.exception.status_code, status)
        self.db.commit.assert_not_called()
        self.db.add.assert_not_called()

    def configure_subtask(self):
        self.parent = SimpleNamespace(
            id=10,
            project_id=5,
            parent_task_id=None,
            status=TaskStatus.in_progress,
            archived_at=None,
            due_at=self.now + timedelta(days=5),
        )

        self.task.id = 11
        self.task.project_id = None
        self.task.parent_task_id = 10
        self.task.due_at = self.now + timedelta(days=3)

        self.db.execute.return_value.first.return_value = (
            SimpleNamespace(
                project_id=None,
                parent_task_id=10,
            )
        )

        self.db.scalar.side_effect = [
            5,
            self.project,
            self.parent,
            self.task,
        ]

    def test_title_change_creates_audit(self):
        result = self.update(
            self.make_data(title="Updated task title")
        )

        self.assertEqual(result.title, "Updated task title")
        self.assertEqual(self.task.updated_at, self.now)

        audit = self.db.add.call_args.args[0]

        self.assertEqual(audit.action, "task_details_updated")
        self.assertEqual(
            audit.change_summary["changes"]["title"],
            {
                "before": "Original task",
                "after": "Updated task title",
            },
        )
        self.db.commit.assert_called_once()

    def test_identical_details_create_no_audit(self):
        original_updated_at = self.task.updated_at

        self.update(self.make_data())

        self.db.add.assert_not_called()
        self.assertEqual(
            self.task.updated_at,
            original_updated_at,
        )
        self.db.commit.assert_called_once()

    def test_employee_cannot_edit_task(self):
        self.manager.role = UserRole.employee

        self.assert_rejected(
            self.make_data(title="Unauthorized edit"),
            status=403,
        )

        self.db.execute.assert_not_called()
        self.db.scalar.assert_not_called()

    def test_completed_task_cannot_be_edited(self):
        self.task.status = TaskStatus.done

        self.assert_rejected(
            self.make_data(title="Attempted edit")
        )

        self.db.rollback.assert_called_once()

    def test_overdue_task_title_can_change_without_new_deadline(self):
        self.task.due_at = self.now - timedelta(days=1)

        result = self.update(
            self.make_data(title="Clarified overdue task")
        )

        self.assertEqual(result.due_at, self.task.due_at)
        self.assertEqual(result.title, "Clarified overdue task")
        self.db.commit.assert_called_once()

    def test_changed_deadline_must_be_future(self):
        self.assert_rejected(
            self.make_data(due_at=self.now),
            status=422,
        )

        self.db.rollback.assert_called_once()

    def test_main_deadline_cannot_precede_child_deadline(self):
        self.db.scalar.side_effect = [
            self.project,
            self.task,
            11,  # A conflicting non-archived subtask exists.
        ]

        self.assert_rejected(
            self.make_data(
                due_at=self.now + timedelta(days=2)
            )
        )

        self.db.rollback.assert_called_once()

    def test_subtask_deadline_cannot_exceed_parent(self):
        self.configure_subtask()

        self.assert_rejected(
            self.make_data(
                due_at=self.parent.due_at + timedelta(seconds=1)
            )
        )

        self.db.rollback.assert_called_once()

    def test_subtask_deadline_can_equal_parent(self):
        self.configure_subtask()

        result = self.update(
            self.make_data(due_at=self.parent.due_at)
        )

        self.assertEqual(result.due_at, self.parent.due_at)
        self.assertEqual(result.project_id, self.project.id)
        self.assertEqual(result.parent_task_id, self.parent.id)
        self.db.commit.assert_called_once()

    def test_description_can_be_cleared(self):
        result = self.update(
            self.make_data(description=None)
        )

        self.assertIsNone(result.description)

        audit = self.db.add.call_args.args[0]
        self.assertEqual(
            audit.change_summary["changes"]["description"],
            {
                "before": "Original description",
                "after": None,
            },
        )


if __name__ == "__main__":
    unittest.main()