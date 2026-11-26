import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.dependencies import require_manager
from app.routers.core import tasks as routes
from database import get_db
from model import TaskPriority, TaskStatus, UserRole


# Service and database access are mocked.
# These tests verify router wiring, not real session authentication.

class TaskDetailsRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(routes.router)

        self.manager = SimpleNamespace(
            id=1,
            is_active=True,
            role=UserRole.admin_manager,
        )
        self.db = MagicMock()

        def override_manager():
            return self.manager

        def override_db():
            yield self.db

        self.app.dependency_overrides[require_manager] = (
            override_manager
        )
        self.app.dependency_overrides[get_db] = override_db
        self.addCleanup(self.app.dependency_overrides.clear)

        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)

        self.now = datetime.now(timezone.utc)
        self.due_at = self.now + timedelta(days=5)

        self.body = {
            "title": "Updated frontend task",
            "description": "Updated requirements",
            "priority": TaskPriority.medium.value,
            "due_at": self.due_at.isoformat(),
            "reason": "Manager clarified the task requirements",
        }

        self.headers = {"X-Requested-With": "office-pms"}

        service_patch = patch.object(
            routes.details_service,
            "update_task_details",
            return_value={
                "id": 10,
                "project_id": 5,
                "parent_task_id": None,
                "title": self.body["title"],
                "description": self.body["description"],
                "priority": TaskPriority.medium,
                "status": TaskStatus.in_progress,
                "due_at": self.due_at,
                "updated_at": self.now,
            },
        )

        self.update_service = service_patch.start()
        self.addCleanup(service_patch.stop)

    def put(self, body=None, headers=None, task_id=10):
        return self.client.put(
            f"/tasks/{task_id}/details",
            json=self.body if body is None else body,
            headers=self.headers if headers is None else headers,
        )

    def test_valid_request_reaches_service(self):
        response = self.put()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers["cache-control"],
            "no-store",
        )

        self.update_service.assert_called_once()
        arguments = self.update_service.call_args.kwargs

        self.assertEqual(arguments["task_id"], 10)
        self.assertIs(arguments["current_manager"], self.manager)
        self.assertIs(arguments["db"], self.db)
        self.assertEqual(
            arguments["data"].title,
            self.body["title"],
        )

    def test_missing_write_header_is_rejected(self):
        response = self.put(headers={})

        self.assertEqual(response.status_code, 403)
        self.update_service.assert_not_called()

    def test_manager_dependency_denial_blocks_service(self):
        def deny_manager():
            raise HTTPException(
                status_code=403,
                detail="Manager permission is required",
            )

        self.app.dependency_overrides[require_manager] = (
            deny_manager
        )

        response = self.put()

        self.assertEqual(response.status_code, 403)
        self.update_service.assert_not_called()

    def test_timezone_is_required(self):
        body = {
            **self.body,
            "due_at": self.due_at.replace(tzinfo=None).isoformat(),
        }

        response = self.put(body=body)

        self.assertEqual(response.status_code, 422)
        self.update_service.assert_not_called()

    def test_assignment_cannot_be_changed_through_details(self):
        response = self.put(
            body={**self.body, "assignee_id": 99}
        )

        self.assertEqual(response.status_code, 422)
        self.update_service.assert_not_called()

    def test_all_editable_fields_are_required(self):
        body = dict(self.body)
        del body["description"]

        response = self.put(body=body)

        self.assertEqual(response.status_code, 422)
        self.update_service.assert_not_called()

    def test_invalid_task_id_is_rejected(self):
        response = self.put(task_id=0)

        self.assertEqual(response.status_code, 422)
        self.update_service.assert_not_called()

    def test_service_conflict_is_returned(self):
        self.update_service.side_effect = HTTPException(
            status_code=409,
            detail="The main task is unavailable for editing",
        )

        response = self.put()

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json()["detail"],
            "The main task is unavailable for editing",
        )


if __name__ == "__main__":
    unittest.main()