import os
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import HTTPException, Response
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.schemas.report_reviewers import ReportEntryReviewerReassign
from app.schemas.report_reviews import ReportEntryReviewCreate
from app.services.core.project_memberships import remove_project_member
from app.services.report_review_queue import list_my_pending_reviews
from app.services.report_reviewer_reassignment import (
    reassign_submitted_entry_reviewer,
)
from app.services.report_reviews import review_report_entry
from config import settings
from database import engine
from model import (
    AuditEvent,
    DailyReport,
    Project,
    ProjectMembership,
    ProjectStatus,
    ReportEntry,
    ReportEntryReview,
    ReportRequirement,
    ReportRevision,
    ReportType,
    RequirementState,
    ReviewDecision,
    Seniority,
    Specialty,
    User,
    UserRole,
)
from security import hash_password


@unittest.skipUnless(
    os.environ.get("RUN_PMS_INTEGRATION") == "1",
    "Set RUN_PMS_INTEGRATION=1 to run PostgreSQL tests",
)
class ReportReviewerMembershipTests(unittest.TestCase):
    def setUp(self):
        if settings.db_name != "office_pms_test":
            raise RuntimeError(
                "Integration tests require office_pms_test"
            )

        self.connection = engine.connect()
        self.addCleanup(self.connection.close)

        actual_database = self.connection.scalar(
            text("SELECT current_database()")
        )
        self.connection.rollback()

        if actual_database != "office_pms_test":
            raise RuntimeError(
                "Connected database is not office_pms_test"
            )

        self.outer_transaction = self.connection.begin()
        self.addCleanup(self.rollback_test_data)

        self.db = Session(
            bind=self.connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        self.addCleanup(self.db.close)

        self.create_fixture()

    def rollback_test_data(self):
        if self.outer_transaction.is_active:
            self.outer_transaction.rollback()

    def create_fixture(self):
        suffix = uuid4().hex
        self.now = datetime.now(timezone.utc)
        joined_at = self.now - timedelta(days=3)

        specialty = Specialty(
            name=f"Review Test Specialty {suffix}",
            is_active=True,
        )
        other_specialty = Specialty(
            name=f"Other Review Specialty {suffix}",
            is_active=True,
        )

        self.db.add_all([specialty, other_specialty])
        self.db.flush()

        self.other_specialty_id = other_specialty.id
        password_hash = hash_password(
            "Integration-test-password-only!"
        )

        self.manager = User(
            full_name="Review Test Manager",
            email=f"manager-{suffix}@example.com",
            password_hash=password_hash,
            role=UserRole.admin_manager,
            is_active=True,
            created_at=joined_at,
        )

        self.author = User(
            full_name="Review Test Junior",
            email=f"junior-{suffix}@example.com",
            password_hash=password_hash,
            role=UserRole.employee,
            seniority=Seniority.junior,
            specialty_id=specialty.id,
            is_active=True,
            created_at=joined_at,
        )

        self.old_reviewer = User(
            full_name="Original Test Senior",
            email=f"old-senior-{suffix}@example.com",
            password_hash=password_hash,
            role=UserRole.employee,
            seniority=Seniority.senior,
            specialty_id=specialty.id,
            is_active=True,
            created_at=joined_at,
        )

        self.new_reviewer = User(
            full_name="Replacement Test Senior",
            email=f"new-senior-{suffix}@example.com",
            password_hash=password_hash,
            role=UserRole.employee,
            seniority=Seniority.senior,
            specialty_id=specialty.id,
            is_active=True,
            created_at=joined_at,
        )

        self.db.add_all([
            self.manager,
            self.author,
            self.old_reviewer,
            self.new_reviewer,
        ])
        self.db.flush()

        self.project = Project(
            name=f"Review Membership Test {suffix}",
            start_date=joined_at.date(),
            target_end_date=(self.now + timedelta(days=7)).date(),
            status=ProjectStatus.active,
            archived_at=None,
            created_by=self.manager.id,
            created_at=joined_at,
        )

        self.db.add(self.project)
        self.db.flush()

        self.memberships = {}

        for user in (
            self.author,
            self.old_reviewer,
            self.new_reviewer,
        ):
            membership = ProjectMembership(
                project_id=self.project.id,
                user_id=user.id,
                assigned_by=self.manager.id,
                joined_at=joined_at,
                left_at=None,
            )
            self.db.add(membership)
            self.memberships[user.id] = membership

        self.requirement = ReportRequirement(
            user_id=self.author.id,
            work_date=self.now.date(),
            due_at=self.now + timedelta(hours=1),
            requirement_state=RequirementState.required,
        )

        self.db.add(self.requirement)
        self.db.flush()

        self.report = DailyReport(
            requirement_id=self.requirement.id,
            report_type=ReportType.junior_update,
        )
        self.db.add(self.report)
        self.db.flush()

        self.revision = ReportRevision(
            report_id=self.report.id,
            version_number=1,
            created_at=self.now - timedelta(hours=2),
            submitted_at=self.now - timedelta(hours=1),
        )
        self.db.add(self.revision)
        self.db.flush()

        self.entry = ReportEntry(
            revision_id=self.revision.id,
            task_id=None,
            project_id=self.project.id,
            completed_work="Completed the test project layout.",
            remaining_work="Review the layout before integration.",
            blocker_note=None,
            reviewer_id=self.old_reviewer.id,
        )

        self.db.add(self.entry)
        self.db.flush()

        # Release the fixture savepoint, not the outer transaction.
        # A service rollback must not remove fixture records.
        self.db.commit()

    def reassign(self, expected_id=None, manager=None):
        return reassign_submitted_entry_reviewer(
            db=self.db,
            entry_id=self.entry.id,
            data=ReportEntryReviewerReassign(
                expected_reviewer_id=(
                    self.old_reviewer.id
                    if expected_id is None
                    else expected_id
                ),
                reviewer_id=self.new_reviewer.id,
                reason="The original reviewer is unavailable for this review.",
            ),
            current_manager=(
                self.manager if manager is None else manager
            ),
        )

    def remove_old_reviewer(self):
        return remove_project_member(
            project_id=self.project.id,
            user_id=self.old_reviewer.id,
            response=Response(),
            current_manager=self.manager,
            db=self.db,
            x_requested_with="office-pms",
        )

    def save_review(self, reviewer):
        return review_report_entry(
            db=self.db,
            entry_id=self.entry.id,
            data=ReportEntryReviewCreate(
                decision=ReviewDecision.approved,
                feedback=None,
            ),
            current_user=reviewer,
        )

    def assert_membership_active(self):
        membership = self.memberships[self.old_reviewer.id]
        self.db.refresh(membership)
        self.assertIsNone(membership.left_at)

    def assert_reviewer_unchanged(self):
        self.db.refresh(self.entry)
        self.assertEqual(
            self.entry.reviewer_id,
            self.old_reviewer.id,
        )

    # ========================================================
    # REASSIGNMENT AND REVIEW ACCESS
    # ========================================================

    def test_reassignment_updates_queue_and_preserves_content(self):
        original_text = (
            self.entry.completed_work,
            self.entry.remaining_work,
            self.entry.blocker_note,
        )
        original_submitted_at = self.revision.submitted_at

        result = self.reassign()

        self.assertEqual(result.reviewer_id, self.new_reviewer.id)

        old_queue = list_my_pending_reviews(
            db=self.db,
            current_user=self.old_reviewer,
        )
        new_queue = list_my_pending_reviews(
            db=self.db,
            current_user=self.new_reviewer,
        )

        self.assertNotIn(
            self.entry.id,
            [item.entry_id for item in old_queue],
        )
        self.assertIn(
            self.entry.id,
            [item.entry_id for item in new_queue],
        )

        self.db.refresh(self.entry)
        self.db.refresh(self.revision)

        self.assertEqual(
            (
                self.entry.completed_work,
                self.entry.remaining_work,
                self.entry.blocker_note,
            ),
            original_text,
        )
        self.assertEqual(
            self.revision.submitted_at,
            original_submitted_at,
        )

        audits = self.db.scalars(
            select(AuditEvent).where(
                AuditEvent.action
                == "submitted_report_reviewer_reassigned",
                AuditEvent.record_type == "report_entry",
                AuditEvent.record_id == self.entry.id,
            )
        ).all()

        self.assertEqual(len(audits), 1)
        self.assertEqual(
            audits[0].change_summary["previous_reviewer_id"],
            self.old_reviewer.id,
        )
        self.assertEqual(
            audits[0].change_summary["new_reviewer_id"],
            self.new_reviewer.id,
        )

        with self.assertRaises(HTTPException) as caught:
            self.save_review(self.old_reviewer)

        self.assertEqual(caught.exception.status_code, 404)

        saved = self.save_review(self.new_reviewer)
        self.assertEqual(saved.reviewer_id, self.new_reviewer.id)

    def test_stale_expected_reviewer_is_rejected(self):
        self.reassign()

        with self.assertRaises(HTTPException) as caught:
            self.reassign()

        self.assertEqual(caught.exception.status_code, 409)

        self.db.refresh(self.entry)
        self.assertEqual(
            self.entry.reviewer_id,
            self.new_reviewer.id,
        )

        audits = self.db.scalars(
            select(AuditEvent).where(
                AuditEvent.action
                == "submitted_report_reviewer_reassigned",
                AuditEvent.record_id == self.entry.id,
            )
        ).all()

        self.assertEqual(len(audits), 1)

    def test_saved_review_prevents_reassignment(self):
        saved = self.save_review(self.old_reviewer)

        with self.assertRaises(HTTPException) as caught:
            self.reassign()

        self.assertEqual(caught.exception.status_code, 409)
        self.assert_reviewer_unchanged()

        review = self.db.get(ReportEntryReview, saved.id)
        self.assertEqual(review.reviewer_id, self.old_reviewer.id)
        self.assertEqual(review.decision, ReviewDecision.approved)

    def test_wrong_specialty_is_rejected(self):
        self.new_reviewer.specialty_id = self.other_specialty_id
        self.db.commit()

        with self.assertRaises(HTTPException) as caught:
            self.reassign()

        self.assertEqual(caught.exception.status_code, 409)
        self.assert_reviewer_unchanged()

    def test_inactive_replacement_is_rejected(self):
        self.new_reviewer.is_active = False
        self.db.commit()

        with self.assertRaises(HTTPException) as caught:
            self.reassign()

        self.assertEqual(caught.exception.status_code, 409)
        self.assert_reviewer_unchanged()

    def test_replacement_without_membership_is_rejected(self):
        self.memberships[self.new_reviewer.id].left_at = self.now
        self.db.commit()

        with self.assertRaises(HTTPException) as caught:
            self.reassign()

        self.assertEqual(caught.exception.status_code, 409)
        self.assert_reviewer_unchanged()

    def test_employee_cannot_reassign(self):
        with self.assertRaises(HTTPException) as caught:
            self.reassign(manager=self.old_reviewer)

        self.assertEqual(caught.exception.status_code, 403)
        self.assert_reviewer_unchanged()

    # ========================================================
    # MEMBERSHIP REMOVAL
    # ========================================================

    def test_pending_submitted_review_blocks_removal(self):
        with self.assertRaises(HTTPException) as caught:
            self.remove_old_reviewer()

        self.assertEqual(caught.exception.status_code, 409)
        self.assertIn("unreviewed entry", caught.exception.detail)
        self.assert_membership_active()

    def test_pending_draft_review_blocks_removal(self):
        self.revision.submitted_at = None
        self.db.commit()

        with self.assertRaises(HTTPException) as caught:
            self.remove_old_reviewer()

        self.assertEqual(caught.exception.status_code, 409)
        self.assertIn("unreviewed entry", caught.exception.detail)
        self.assert_membership_active()

    def test_saved_review_allows_removal(self):
        saved = self.save_review(self.old_reviewer)

        result = self.remove_old_reviewer()

        self.assertIsNotNone(result.left_at)

        self.db.refresh(self.entry)
        self.assertEqual(
            self.entry.reviewer_id,
            self.old_reviewer.id,
        )

        # Removal preserves the saved review.
        review = self.db.get(ReportEntryReview, saved.id)
        self.assertIsNotNone(review)
        self.assertEqual(review.reviewer_id, self.old_reviewer.id)

    def test_superseded_revision_does_not_block_removal(self):
        newer = ReportRevision(
            report_id=self.report.id,
            version_number=2,
            created_at=self.now,
            submitted_at=None,
            reopened_by=self.manager.id,
            reopen_reason="Creating a corrected report revision.",
        )
        self.db.add(newer)
        self.db.commit()

        result = self.remove_old_reviewer()

        self.assertIsNotNone(result.left_at)
        self.assertIsNotNone(
            self.db.get(ReportEntry, self.entry.id)
        )

    def test_office_general_entry_does_not_block_project_departure(self):
        self.entry.project_id = None
        self.db.commit()

        result = self.remove_old_reviewer()

        self.assertIsNotNone(result.left_at)

        # Office-general review does not require project membership.
        saved = self.save_review(self.old_reviewer)
        self.assertEqual(saved.reviewer_id, self.old_reviewer.id)


if __name__ == "__main__":
    unittest.main()