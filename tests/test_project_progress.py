import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi import HTTPException, Response

from app.services.core.project_progress import get_project_progress
from model import TaskStatus


class ProjectProgressTests(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.response = Response()
        self.user = SimpleNamespace(id=7, is_active=True)

        # Project exists; no scope event.
        self.db.scalar.side_effect = [1, None]

    def read_progress(self, rows):
        self.db.execute.return_value.all.return_value = rows

        return get_project_progress(
            project_id=1,
            response=self.response,
            current_user=self.user,
            db=self.db,
        )

    def test_progress_is_average_of_main_tasks(self):
        result = self.read_progress([
            (10, TaskStatus.done, 100),
            (11, TaskStatus.in_progress, 40),
        ])

        self.assertEqual(result.main_task_count, 2)
        self.assertEqual(result.completed_main_task_count, 1)
        self.assertEqual(result.progress_percent, 70)
        self.assertEqual(
            self.response.headers["Cache-Control"],
            "no-store",
        )

    def test_progress_uses_remaining_tasks(self):
        # Represents the query result after the 100% main task
        # has been excluded because it was archived.
        result = self.read_progress([
            (11, TaskStatus.in_progress, 40),
        ])

        self.assertEqual(result.main_task_count, 1)
        self.assertEqual(result.completed_main_task_count, 0)
        self.assertEqual(result.progress_percent, 40)

    def test_no_remaining_tasks_returns_no_percentage(self):
        result = self.read_progress([])

        self.assertEqual(result.main_task_count, 0)
        self.assertEqual(result.completed_main_task_count, 0)
        self.assertIsNone(result.progress_percent)

    def test_missing_progress_history_is_rejected(self):
        with self.assertRaises(HTTPException) as caught:
            self.read_progress([
                (10, TaskStatus.in_progress, None),
            ])

        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(
            caught.exception.detail,
            "Project task progress history is incomplete",
        )

    def test_missing_project_returns_404(self):
        self.db.scalar.side_effect = [None]

        with self.assertRaises(HTTPException) as caught:
            self.read_progress([])

        self.assertEqual(caught.exception.status_code, 404)
        self.db.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()