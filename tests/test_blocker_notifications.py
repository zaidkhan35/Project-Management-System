"""Recipient policy plus real PostgreSQL transactions for blocker events."""
import os
import unittest
from unittest.mock import patch
from fastapi import Response, HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from app.services.blocker_notifications import recipients
from app.services.core.blockers import create_task_blocker, resolve_blocker
from app.schemas.core.blockers import BlockerCreate, BlockerResolve
from app.services.notifications import list_my_notifications, mark_my_notification_read
from test_historical_report_workflow import HistoricalReportWorkflowTests
from model import Blocker, Notification, ProjectMembership, ProjectStatus, TaskStatus

class RecipientTests(unittest.TestCase):
    def test_creation(self):
        self.assertEqual(recipients('blocker_created',actor=1,responsible=2,reporter=1,assignee=1,manager=3),{2,3})
    def test_resolution(self):
        self.assertEqual(recipients('blocker_resolved',actor=2,responsible=2,reporter=1,assignee=1,manager=3),{1,3})
    def test_manager_reporter_is_not_lost(self):
        self.assertEqual(recipients('blocker_resolved',actor=2,responsible=2,reporter=3,assignee=1,manager=3),{1,3})
    def test_no_self_or_duplicate_recipients(self):
        self.assertEqual(recipients('blocker_created',actor=3,responsible=3,reporter=3,assignee=3,manager=3),set())
        self.assertEqual(recipients('blocker_resolved',actor=2,responsible=2,reporter=1,assignee=1,manager=1),{1})

@unittest.skipUnless(os.environ.get('RUN_PMS_INTEGRATION')=='1','Requires isolated PostgreSQL')
class BlockerTransactionTests(unittest.TestCase):
    create_fixture = HistoricalReportWorkflowTests.create_fixture
    rollback_test_data = HistoricalReportWorkflowTests.rollback_test_data
    def setUp(self):
        HistoricalReportWorkflowTests.setUp(self)
        self.project.status=ProjectStatus.active;self.project.archived_at=None
        self.task.status=TaskStatus.in_progress;self.task.completed_at=None;self.task.archived_at=None
        self.db.execute(update(ProjectMembership).where(ProjectMembership.project_id==self.project.id).values(left_at=None))
        self.db.commit()
    def create(self,actor=None):
        return create_task_blocker(task_id=self.task.id,data=BlockerCreate(description='Testing must finish before deployment',responsible_user_id=self.ahmad.id),response=Response(),current_user=actor or self.yahya,db=self.db,x_requested_with='office-pms')
    def test_created_resolved_persist_and_own_inbox(self):
        blocker=self.create()
        notes=self.db.scalars(select(Notification).where(Notification.blocker_id==blocker.id)).all()
        self.assertEqual({n.recipient_id for n in notes},{self.ahmad.id,self.manager.id})
        resolve_blocker(blocker_id=blocker.id,data=BlockerResolve(resolution_note='Testing passed'),response=Response(),current_user=self.ahmad,db=self.db,x_requested_with='office-pms')
        resolved=self.db.scalars(select(Notification).where(Notification.blocker_id==blocker.id,Notification.event_type=='blocker_resolved')).all()
        self.assertEqual({n.recipient_id for n in resolved},{self.yahya.id,self.manager.id})
        inbox=list_my_notifications(self.db,self.yahya)
        self.assertTrue(all(n.event_type=='blocker_resolved' for n in inbox))
        with self.assertRaises(HTTPException) as error: mark_my_notification_read(self.db,notes[0].id,self.yahya)
        self.assertEqual(error.exception.status_code,404)
    def test_manager_reporter_gets_resolution(self):
        blocker=self.create(self.manager)
        resolve_blocker(blocker_id=blocker.id,data=BlockerResolve(resolution_note='Ready'),response=Response(),current_user=self.ahmad,db=self.db,x_requested_with='office-pms')
        targets=self.db.scalars(select(Notification.recipient_id).where(Notification.blocker_id==blocker.id,Notification.event_type=='blocker_resolved')).all()
        self.assertEqual(sorted(targets),sorted([self.manager.id,self.yahya.id]))
    def test_notification_failure_rolls_back_blocker(self):
        with patch('app.services.core.blockers.emit_blocker_notifications',side_effect=SQLAlchemyError('test failure')):
            with self.assertRaises(HTTPException): self.create()
        self.assertFalse(self.db.scalars(select(Blocker).where(Blocker.task_id==self.task.id)).all())
    def test_responsible_list_and_bulk_read_are_scoped(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from database import get_db
        from app.dependencies import get_current_user
        from app.routers.core.blockers import router as blockers_router
        from app.routers.notifications import router as notifications_router
        app=FastAPI();app.include_router(blockers_router);app.include_router(notifications_router)
        app.dependency_overrides[get_db]=lambda:self.db
        app.dependency_overrides[get_current_user]=lambda:self.ahmad
        blocker=self.create()
        with TestClient(app) as client:
            result=client.get('/blockers/responsible-for-me')
            self.assertEqual(result.status_code,200)
            self.assertEqual([b['id'] for b in result.json()],[blocker.id])
            self.assertEqual(client.patch('/notifications/read-all').status_code,403)
            self.assertEqual(client.patch('/notifications/read-all',headers={'X-Requested-With':'office-pms'}).status_code,200)
            mine=self.db.scalar(select(Notification).where(Notification.blocker_id==blocker.id,Notification.recipient_id==self.ahmad.id))
            manager=self.db.scalar(select(Notification).where(Notification.blocker_id==blocker.id,Notification.recipient_id==self.manager.id))
            self.assertIsNotNone(mine.read_at);self.assertIsNone(manager.read_at)
