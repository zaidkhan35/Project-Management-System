import os
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from queue import Queue
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import delete, select, text

from config import settings
from database import SessionLocal
from model import (
    AuditEvent,
    BackgroundJob,
    JobStatus,
    User,
    UserRole,
)
from security import hash_password
from app.services.email_job_resolution import resolve_email_job
from app.services.email_job_results import record_email_job_result


@unittest.skipUnless(
    os.environ.get("RUN_PMS_INTEGRATION") == "1",
    "Set RUN_PMS_INTEGRATION=1 to run database tests",
)
class EmailResolutionConcurrencyTests(unittest.TestCase):
    def test_manager_closure_blocks_delayed_worker_result(self):
        if settings.db_name != "office_pms_test":
            raise RuntimeError("Use DB_NAME=office_pms_test")

        with SessionLocal() as db:
            actual_database = db.scalar(
                text("SELECT current_database()")
            )

            if actual_database != "office_pms_test":
                raise RuntimeError("Connected to the wrong database")

        manager_id = None
        job_id = None
        manager_db = None
        executor = None

        suffix = uuid4().hex
        now = datetime.now(timezone.utc)
        expired_lease = now - timedelta(minutes=5)
        message_id = f"<{suffix}@example.com>"

        try:
            # Commit isolated fixtures so separate connections see them.
            with SessionLocal() as db:
                manager = User(
                    full_name="Email Concurrency Test Manager",
                    email=f"email-test-{suffix}@example.com",
                    password_hash=hash_password(
                        "Email concurrency test password 2026!"
                    ),
                    role=UserRole.admin_manager,
                    is_active=True,
                )
                db.add(manager)
                db.flush()
                manager_id = manager.id

                job = BackgroundJob(
                    job_type="daily_report_reminder_email",
                    status=JobStatus.running,
                    attempts=1,
                    scheduled_at=now - timedelta(minutes=10),
                    locked_until=expired_lease,
                    deduplication_key=f"concurrency-test:{suffix}",
                    payload={
                        "notification_id": 1,
                        "email_message_id": message_id,
                        "email_recovery_needed": True,
                    },
                )
                db.add(job)
                db.flush()
                job_id = job.id
                db.commit()

            # Synthetic preparation data is sufficient for this test:
            # closure must reject the worker BEFORE any delivery lookup.
            prepared = SimpleNamespace(
                job_id=job_id,
                attempt_number=1,
                notification_id=1,
                delivery_id=1,
                message_id=message_id,
                lease_expires_at=expired_lease,
                deadline_at=now + timedelta(minutes=10),
            )

            worker_pid_queue = Queue()

            def delayed_worker():
                with SessionLocal() as db:
                    db.execute(
                        text("SET LOCAL lock_timeout = '10s'")
                    )
                    worker_pid_queue.put(
                        db.scalar(text("SELECT pg_backend_pid()"))
                    )

                    try:
                        record_email_job_result(
                            db=db,
                            prepared=prepared,
                            message_id=message_id,
                        )
                    except HTTPException as exc:
                        return exc.status_code, exc.detail

                    return 200, "Unexpectedly accepted the result"

            # Hold the job lock in the manager's transaction.
            manager_db = SessionLocal()
            manager = manager_db.get(User, manager_id)

            manager_db.scalar(
                select(BackgroundJob)
                .where(BackgroundJob.id == job_id)
                .with_for_update()
            )

            manager_pid = manager_db.scalar(
                text("SELECT pg_backend_pid()")
            )

            executor = ThreadPoolExecutor(max_workers=1)
            future = executor.submit(delayed_worker)
            worker_pid = worker_pid_queue.get(timeout=5)

            # Verify actual database blocking rather than relying on
            # an arbitrary sleep to assume the worker has started.
            blocked = False
            deadline = time.monotonic() + 5

            with SessionLocal() as observer:
                while time.monotonic() < deadline:
                    blockers = observer.scalar(
                        text("SELECT pg_blocking_pids(:pid)"),
                        {"pid": worker_pid},
                    )

                    if manager_pid in blockers:
                        blocked = True
                        break

                    if future.done():
                        break

                    time.sleep(0.05)

            self.assertTrue(
                blocked,
                "Worker did not wait on the manager's job lock",
            )

            # This test worker only records a synthetic result.
            # No SMTP process exists or sends anything in this test.
            result = resolve_email_job(
                db=manager_db,
                job_id=job_id,
                expected_attempt_number=1,
                resolution_note=(
                    "Test SMTP activity is stopped; close without resend."
                ),
                current_manager=manager,
                worker_stopped_confirmed=True,
            )

            self.assertEqual(result["status"], JobStatus.cancelled)

            # Manager commit releases the lock.
            # The worker must observe the committed cancellation.
            status_code, detail = future.result(timeout=15)

            self.assertEqual(status_code, 409)
            self.assertIn("closed or cancelled", detail.lower())

            with SessionLocal() as db:
                saved_job = db.get(BackgroundJob, job_id)

                self.assertEqual(
                    saved_job.status,
                    JobStatus.cancelled,
                )
                self.assertIsNone(saved_job.locked_until)
                self.assertIsNone(saved_job.next_attempt_at)
                self.assertFalse(
                    saved_job.payload["email_recovery_needed"]
                )
                self.assertEqual(
                    saved_job.payload["email_resolution"]["manager_id"],
                    manager_id,
                )

                actions = list(
                    db.scalars(
                        select(AuditEvent.action)
                        .where(
                            AuditEvent.record_type == "background_job",
                            AuditEvent.record_id == job_id,
                        )
                    ).all()
                )

                self.assertEqual(
                    actions,
                    ["email_job_resolved_without_resend"],
                )

        finally:
            # Release locks before waiting for the worker to finish.
            if manager_db is not None:
                manager_db.close()

            if executor is not None:
                executor.shutdown(wait=True)

            # Delete only records created by this test.
            with SessionLocal() as db:
                if job_id is not None:
                    db.execute(
                        delete(AuditEvent).where(
                            AuditEvent.record_type == "background_job",
                            AuditEvent.record_id == job_id,
                        )
                    )
                    db.execute(
                        delete(BackgroundJob).where(
                            BackgroundJob.id == job_id
                        )
                    )

                if manager_id is not None:
                    db.execute(
                        delete(User).where(User.id == manager_id)
                    )

                db.commit()


if __name__ == "__main__":
    unittest.main()