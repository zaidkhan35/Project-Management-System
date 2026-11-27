"""Run only against office_pms_test: HTTP routing + real PostgreSQL services.
Authentication is injected; session authentication is covered by directory tests.
"""
import os
import unittest
from datetime import date, datetime, timezone
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from tests.test_historical_report_workflow import HistoricalReportWorkflowTests
from app.dependencies import get_current_user
from app.routers.daily_reports import router
from app.routers.employee_directory import router as directory_router
from app.routers.core.comments import router as comments_router
from database import get_db
from model import DailyReport, ReportRequirement, RequirementState

@unittest.skipUnless(os.environ.get('RUN_PMS_INTEGRATION')=='1','Set RUN_PMS_INTEGRATION=1 for isolated PostgreSQL tests')
class ReportingApiTests(HistoricalReportWorkflowTests):
    def setUp(self):
        super().setUp()
        app=FastAPI();app.include_router(router);app.include_router(directory_router);app.include_router(comments_router)
        self.actor=self.ahmad
        app.dependency_overrides[get_current_user]=lambda:self.actor
        def db_override():yield self.db
        app.dependency_overrides[get_db]=db_override
        self.client=TestClient(app);self.addCleanup(self.client.close)
        self.headers={'X-Requested-With':'office-pms'}

    def test_wrong_historical_owner_rejected_via_http(self):
        self.actor=self.yahya
        req=ReportRequirement(user_id=self.yahya.id,work_date=date(2026,11,9),due_at=datetime(2026,11,9,11,30,tzinfo=timezone.utc),requirement_state=RequirementState.required)
        self.db.add(req);self.db.flush()
        response=self.client.post(f'/daily-reports/requirements/{req.id}/draft',headers=self.headers,json={'entries':[{'task_id':self.task.id,'completed_work':'Unassigned work','remaining_work':'Nothing'}]})
        self.assertEqual(response.status_code,403,response.text)
        self.assertIn('reporting checkpoint',response.json()['detail'])
        self.assertIsNone(self.db.scalar(select(DailyReport).where(DailyReport.requirement_id==req.id)))

    def test_historical_owner_and_duplicate_recovery_via_http(self):
        path=f'/daily-reports/requirements/{self.requirement.id}/draft'
        body={'entries':[{'task_id':self.task.id,'completed_work':'Historical assigned work','remaining_work':'Handed over'}]}
        first=self.client.post(path,headers=self.headers,json=body)
        self.assertEqual(first.status_code,201,first.text)
        duplicate=self.client.post(path,headers=self.headers,json=body)
        self.assertEqual(duplicate.status_code,409,duplicate.text)
        existing=self.client.get(f'/daily-reports/requirements/{self.requirement.id}')
        self.assertEqual(existing.status_code,200)
        self.assertEqual(existing.json()['id'],first.json()['id'])
        self.assertEqual(self.db.scalar(select(func.count()).select_from(DailyReport).where(DailyReport.requirement_id==self.requirement.id)),1)

    def test_database_unique_report_guard(self):
        self.db.add(DailyReport(requirement_id=self.requirement.id,report_type='senior_report'));self.db.flush()
        with self.assertRaises(IntegrityError):
            with self.db.begin_nested():
                self.db.add(DailyReport(requirement_id=self.requirement.id,report_type='senior_report'));self.db.flush()

    def test_directory_projection_on_postgresql(self):
        response=self.client.get('/employees/directory?q=Integration')
        self.assertEqual(response.status_code,200,response.text)
        for person in response.json()['items']:
            self.assertEqual(set(person),{'id','full_name','role','seniority','specialty_id','specialty_name'})

    def test_departed_member_cannot_read_comments(self):
        # Ahmad has left this project; reporting historical work does not grant discussion access.
        response=self.client.get(f'/projects/{self.project.id}/comments')
        self.assertEqual(response.status_code,403,response.text)
        self.actor=self.manager
        self.assertEqual(self.client.get(f'/projects/{self.project.id}/comments').status_code,200)
