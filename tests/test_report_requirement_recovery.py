import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import func, select

from tests import test_historical_report_workflow as workflow
from app.services import report_requirement_recovery as recovery
from model import (
    AuditEvent,
    LeaveRequest,
    LeaveStatus,
    LeaveType,
    OfficeHoliday,
    ReportRequirement,
    RequirementState,
)


# ============================================================
# POSTGRESQL REQUIREMENT RECOVERY TESTS
#
# Reuses the previous test's:
# - office_pms_test database guards
# - isolated outer transaction
# - employee/manager fixtures
# - automatic rollback
#
# The original historical-report workflow test is inherited
# and runs alongside these recovery tests.
# ============================================================

class ReportRequirementRecoveryTests(
    workflow.HistoricalReportWorkflowTests
):
    def setUp(self):
        super().setUp()

        patcher = patch.object(
            recovery,
            "datetime",
            workflow.FixedDateTime,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        # Tuesday: the fixture has no requirement for this date.
        # The controlled current date is Wednesday, November 11.
        self.recovery_date = date(2026, 11, 10)

    def recover(self, *, work_date=None, manager=None):
        return recovery.recover_report_requirement(
            db=self.db,
            user_id=self.ahmad.id,
            work_date=(
                self.recovery_date
                if work_date is None
                else work_date
            ),
            reason="Reporting worker was offline on this date.",
            current_manager=(
                self.manager
                if manager is None
                else manager
            ),
        )

    def recovery_audit_count(self, requirement_id):
        return self.db.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.action == "report_requirement_recovered",
                AuditEvent.record_type == "report_requirement",
                AuditEvent.record_id == requirement_id,
            )
        )

    # --------------------------------------------------------
    # CREATION AND DUPLICATE PROTECTION
    # --------------------------------------------------------

    def test_recovery_preserves_original_deadline(self):
        result = self.recover()

        self.assertEqual(result.user_id, self.ahmad.id)
        self.assertEqual(result.work_date, self.recovery_date)
        self.assertEqual(
            result.requirement_state,
            RequirementState.required,
        )

        # Tuesday 4:30 PM Pakistan = 11:30 AM UTC.
        self.assertEqual(
            result.due_at,
            datetime(
                2026, 11, 10, 11, 30,
                tzinfo=timezone.utc,
            ),
        )

        # Creation time is Wednesday, not backdated to Tuesday.
        self.assertEqual(result.created_at, workflow.TEST_NOW)

        audit = self.db.scalar(
            select(AuditEvent)
            .where(
                AuditEvent.action == "report_requirement_recovered",
                AuditEvent.record_type == "report_requirement",
                AuditEvent.record_id == result.id,
            )
        )

        self.assertIsNotNone(audit)
        self.assertEqual(audit.actor_id, self.manager.id)
        self.assertEqual(
            audit.change_summary["work_date"],
            "2026-11-10",
        )

    def test_repeated_recovery_creates_no_duplicate(self):
        first = self.recover()
        second = self.recover()

        self.assertEqual(first.model_dump(), second.model_dump())

        requirement_count = self.db.scalar(
            select(func.count())
            .select_from(ReportRequirement)
            .where(
                ReportRequirement.user_id == self.ahmad.id,
                ReportRequirement.work_date == self.recovery_date,
            )
        )

        self.assertEqual(requirement_count, 1)
        self.assertEqual(self.recovery_audit_count(first.id), 1)

    def test_existing_requirement_is_not_modified(self):
        existing_id = self.requirement.id
        existing_due = self.requirement.due_at

        result = self.recover(
            work_date=self.requirement.work_date,
        )

        self.assertEqual(result.id, existing_id)
        self.assertEqual(result.due_at, existing_due)
        self.assertEqual(self.recovery_audit_count(existing_id), 0)

    # --------------------------------------------------------
    # PERMISSIONS AND INVALID DATES
    # --------------------------------------------------------

    def test_employee_cannot_recover_requirement(self):
        with self.assertRaises(HTTPException) as caught:
            self.recover(manager=self.ahmad)

        self.assertEqual(caught.exception.status_code, 403)

        existing = self.db.scalar(
            select(ReportRequirement.id)
            .where(
                ReportRequirement.user_id == self.ahmad.id,
                ReportRequirement.work_date == self.recovery_date,
            )
        )

        self.assertIsNone(existing)

    def test_today_and_future_dates_are_rejected(self):
        for work_date in (
            date(2026, 11, 11),
            date(2026, 11, 12),
        ):
            with self.subTest(work_date=work_date):
                with self.assertRaises(HTTPException) as caught:
                    self.recover(work_date=work_date)

                self.assertEqual(caught.exception.status_code, 422)

    def test_date_before_account_creation_is_rejected(self):
        with self.assertRaises(HTTPException) as caught:
            self.recover(work_date=date(2026, 11, 6))

        self.assertEqual(caught.exception.status_code, 409)

    # --------------------------------------------------------
    # EXEMPTIONS
    # --------------------------------------------------------

    def test_office_holiday_creates_exempt_requirement(self):
        holiday = OfficeHoliday(
            holiday_date=self.recovery_date,
            name="Integration test holiday",
            created_by=self.manager.id,
        )

        self.db.add(holiday)
        self.db.flush()

        result = self.recover()

        self.assertEqual(
            result.requirement_state,
            RequirementState.exempt,
        )
        self.assertEqual(result.exemption_reason, "Office holiday")

        saved = self.db.get(ReportRequirement, result.id)
        self.assertEqual(saved.holiday_id, holiday.id)
        self.assertIsNone(saved.leave_request_id)

    def assert_leave_exemption(self, leave_type):
        private_reason = "PRIVATE TEST REASON - must not be exposed"

        leave = LeaveRequest(
            user_id=self.ahmad.id,
            start_date=self.recovery_date,
            end_date=self.recovery_date,
            leave_type=leave_type,
            reason=private_reason,
            status=LeaveStatus.approved,
            decided_by=self.manager.id,
            decided_at=datetime(
                2026, 11, 9, 8, 0,
                tzinfo=timezone.utc,
            ),
        )

        self.db.add(leave)
        self.db.flush()

        result = self.recover()

        self.assertEqual(
            result.requirement_state,
            RequirementState.exempt,
        )
        self.assertEqual(result.exemption_reason, "Approved leave")
        self.assertNotIn(private_reason, result.model_dump_json())

        saved = self.db.get(ReportRequirement, result.id)
        self.assertEqual(saved.leave_request_id, leave.id)
        self.assertIsNone(saved.holiday_id)

        audit = self.db.scalar(
            select(AuditEvent)
            .where(
                AuditEvent.action == "report_requirement_recovered",
                AuditEvent.record_type == "report_requirement",
                AuditEvent.record_id == result.id,
            )
        )

        self.assertNotIn(private_reason, str(audit.change_summary))

    def test_full_day_leave_creates_exempt_requirement(self):
        self.assert_leave_exemption(LeaveType.full_day)

    def test_half_day_leave_creates_exempt_requirement(self):
        self.assert_leave_exemption(LeaveType.half_day)

    def test_weekend_creates_exempt_requirement(self):
        # Move this fixture account's creation date earlier
        # so the weekend is not before account creation.
        self.ahmad.created_at = datetime(
            2026, 11, 1, 4, 0,
            tzinfo=timezone.utc,
        )
        self.db.flush()

        result = self.recover(
            work_date=date(2026, 11, 7),
        )

        self.assertEqual(
            result.requirement_state,
            RequirementState.exempt,
        )
        self.assertEqual(result.exemption_reason, "Weekend")


if __name__ == "__main__":
    unittest.main()