import os
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.schemas.report_reviewers import ReportEntryReviewerReassign
from app.schemas.report_reviews import ReportEntryReviewCreate
from app.services.report_reviewer_reassignment import (
    reassign_submitted_entry_reviewer,
)
from app.services.report_reviews import review_report_entry
from config import settings
from database import engine, SessionLocal
from model import (
    AuditEvent,
    DailyReport,
    Project,
    ProjectMembership,
    ReportEntry,
    ReportEntryReview,
    ReportRequirement,
    ReportRevision,
    ReviewDecision,
    Specialty,
    User,
)

# Import the module, not its TestCase class, so unittest does not
# discover and run that class again through this file.
from tests import test_report_reviewer_membership as fixture_module


@unittest.skipUnless(
    os.environ.get("RUN_PMS_INTEGRATION") == "1",
    "Set RUN_PMS_INTEGRATION=1 to run PostgreSQL tests",
)
class ReportReviewConcurrencyTests(unittest.TestCase):
    def setUp(self):
        if settings.db_name != "office_pms_test":
            raise RuntimeError("Use DB_NAME=office_pms_test")

        with SessionLocal() as db:
            actual_database = db.scalar(
                text("SELECT current_database()")
            )
            if actual_database != "office_pms_test":
                raise RuntimeError("Connected to the wrong database")

        self.ids = None
        self.addCleanup(self.cleanup_fixture)

        # These fixtures must be committed so two connections
        # can see them. This test does not use outer savepoints.
        with Session(bind=engine, expire_on_commit=False) as db:
            fixture = SimpleNamespace(db=db)

            fixture_module.ReportReviewerMembershipTests.create_fixture(
                fixture
            )

            self.ids = {
                "manager": fixture.manager.id,
                "author": fixture.author.id,
                "old": fixture.old_reviewer.id,
                "new": fixture.new_reviewer.id,
                "project": fixture.project.id,
                "requirement": fixture.requirement.id,
                "report": fixture.report.id,
                "revision": fixture.revision.id,
                "entry": fixture.entry.id,
                "specialty": fixture.author.specialty_id,
                "other_specialty": fixture.other_specialty_id,
            }

    def cleanup_fixture(self):
        if self.ids is None:
            return

        ids = self.ids
        user_ids = [
            ids["manager"],
            ids["author"],
            ids["old"],
            ids["new"],
        ]

        # Worker sessions are stopped before this cleanup runs.
        # Delete only records belonging to this isolated fixture.
        with SessionLocal() as db:
            db.execute(text("SET LOCAL lock_timeout = '10s'"))

            db.execute(
                delete(AuditEvent).where(
                    AuditEvent.actor_id.in_(user_ids)
                )
            )
            db.execute(
                delete(ReportEntryReview).where(
                    ReportEntryReview.entry_id == ids["entry"]
                )
            )
            db.execute(
                delete(ReportEntry).where(
                    ReportEntry.id == ids["entry"]
                )
            )
            db.execute(
                delete(ReportRevision).where(
                    ReportRevision.id == ids["revision"]
                )
            )
            db.execute(
                delete(DailyReport).where(
                    DailyReport.id == ids["report"]
                )
            )
            db.execute(
                delete(ReportRequirement).where(
                    ReportRequirement.id == ids["requirement"]
                )
            )
            db.execute(
                delete(ProjectMembership).where(
                    ProjectMembership.project_id == ids["project"]
                )
            )
            db.execute(
                delete(Project).where(
                    Project.id == ids["project"]
                )
            )
            db.execute(
                delete(User).where(User.id.in_(user_ids))
            )
            db.execute(
                delete(Specialty).where(
                    Specialty.id.in_([
                        ids["specialty"],
                        ids["other_specialty"],
                    ])
                )
            )

            db.commit()

    def perform_operation(self, db, operation):
        if operation == "review":
            reviewer = db.get(User, self.ids["old"])

            return review_report_entry(
                db=db,
                entry_id=self.ids["entry"],
                data=ReportEntryReviewCreate(
                    decision=ReviewDecision.approved,
                    feedback=None,
                ),
                current_user=reviewer,
            )

        if operation == "reassign":
            manager = db.get(User, self.ids["manager"])

            return reassign_submitted_entry_reviewer(
                db=db,
                entry_id=self.ids["entry"],
                data=ReportEntryReviewerReassign(
                    expected_reviewer_id=self.ids["old"],
                    reviewer_id=self.ids["new"],
                    reason=(
                        "The original reviewer is unavailable; "
                        "transferring this test review."
                    ),
                ),
                current_manager=manager,
            )

        raise ValueError(f"Unknown operation: {operation}")

    def run_contended_operations(self, winner, loser):
        winner_db = SessionLocal()
        executor = ThreadPoolExecutor(max_workers=1)
        pid_queue = Queue()

        try:
            winner_db.execute(
                text("SET LOCAL lock_timeout = '10s'")
            )
            winner_db.execute(
                text("SET LOCAL statement_timeout = '20s'")
            )

            # Both services lock the project before modifying
            # the entry. Hold that lock to control which wins.
            winner_db.scalar(
                select(Project)
                .where(Project.id == self.ids["project"])
                .with_for_update()
            )

            winner_pid = winner_db.scalar(
                text("SELECT pg_backend_pid()")
            )

            def competing_request():
                with SessionLocal() as db:
                    db.execute(
                        text("SET LOCAL lock_timeout = '10s'")
                    )
                    db.execute(
                        text("SET LOCAL statement_timeout = '20s'")
                    )

                    pid_queue.put(
                        db.scalar(text("SELECT pg_backend_pid()"))
                    )

                    try:
                        self.perform_operation(db, loser)
                    except HTTPException as exc:
                        return exc.status_code, exc.detail

                    return 200, "Operation succeeded"

            future = executor.submit(competing_request)
            loser_pid = pid_queue.get(timeout=5)

            # Confirm that the competing request actually reached
            # PostgreSQL and is waiting for our project lock.
            blocked = False
            deadline = time.monotonic() + 5

            with SessionLocal() as observer:
                while time.monotonic() < deadline:
                    blockers = observer.scalar(
                        text("SELECT pg_blocking_pids(:pid)"),
                        {"pid": loser_pid},
                    )

                    if winner_pid in blockers:
                        blocked = True
                        break

                    if future.done():
                        # Surface unexpected worker exceptions.
                        future.result()
                        break

                    time.sleep(0.05)

            self.assertTrue(
                blocked,
                "Competing request did not wait on the project lock",
            )

            # The real service commits, releasing the project lock.
            self.perform_operation(winner_db, winner)

            return future.result(timeout=25)

        finally:
            # Release the project lock even if an assertion fails.
            winner_db.close()

            # Wait for the worker before deleting fixture records.
            executor.shutdown(wait=True)

    def test_saved_review_blocks_waiting_reassignment(self):
        status_code, detail = self.run_contended_operations(
            winner="review",
            loser="reassign",
        )

        self.assertEqual(status_code, 409)
        self.assertIn("saved review", detail.lower())

        with SessionLocal() as db:
            entry = db.get(ReportEntry, self.ids["entry"])

            reviews = db.scalars(
                select(ReportEntryReview).where(
                    ReportEntryReview.entry_id == self.ids["entry"]
                )
            ).all()

            self.assertEqual(
                entry.reviewer_id,
                self.ids["old"],
            )
            self.assertEqual(len(reviews), 1)
            self.assertEqual(
                reviews[0].reviewer_id,
                self.ids["old"],
            )
            self.assertEqual(
                reviews[0].decision,
                ReviewDecision.approved,
            )

            actions = db.scalars(
                select(AuditEvent.action).where(
                    AuditEvent.actor_id.in_([
                        self.ids["manager"],
                        self.ids["old"],
                    ])
                )
            ).all()

            self.assertEqual(
                list(actions),
                ["report_entry_reviewed"],
            )

    def test_reassignment_blocks_waiting_previous_reviewer(self):
        status_code, detail = self.run_contended_operations(
            winner="reassign",
            loser="review",
        )

        self.assertEqual(status_code, 404)
        self.assertIn(
            "assigned report entry not found",
            detail.lower(),
        )

        with SessionLocal() as db:
            entry = db.get(ReportEntry, self.ids["entry"])

            review_id = db.scalar(
                select(ReportEntryReview.id).where(
                    ReportEntryReview.entry_id == self.ids["entry"]
                )
            )

            self.assertEqual(
                entry.reviewer_id,
                self.ids["new"],
            )
            self.assertIsNone(review_id)

            actions = db.scalars(
                select(AuditEvent.action).where(
                    AuditEvent.actor_id.in_([
                        self.ids["manager"],
                        self.ids["old"],
                    ])
                )
            ).all()

            self.assertEqual(
                list(actions),
                ["submitted_report_reviewer_reassigned"],
            )


if __name__ == "__main__":
    unittest.main()