import os
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from config import settings
from database import engine
from model import AuthSession, PasswordResetToken, User, UserRole
from security import (
    generate_password_reset_token,
    generate_session_token,
    hash_password,
    hash_password_reset_token,
    hash_session_token,
    verify_password,
)
from app.schemas.password_reset import PasswordResetConfirm
from app.services.password_reset import confirm_password_reset


@unittest.skipUnless(
    os.environ.get("RUN_PMS_INTEGRATION") == "1",
    "Set RUN_PMS_INTEGRATION=1 to run database tests",
)
class PasswordResetDatabaseTests(unittest.TestCase):
    def setUp(self):
        if settings.db_name != "office_pms_test":
            raise RuntimeError("Use DB_NAME=office_pms_test")

        self.connection = engine.connect()
        self.addCleanup(self.connection.close)

        self.transaction = self.connection.begin()
        self.addCleanup(self.rollback_transaction)

        actual_database = self.connection.scalar(
            text("SELECT current_database()")
        )

        if actual_database != "office_pms_test":
            raise RuntimeError("Connected to the wrong database")

        self.db = Session(
            bind=self.connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        self.addCleanup(self.db.close)

        now = datetime.now(timezone.utc)
        suffix = uuid4().hex

        self.old_password = "Original secure password 2026!"
        self.new_password = "Replacement secure password 2026!"

        # Managers also support password reset.
        # Using this role avoids unrelated specialty fixtures.
        self.user = User(
            full_name="Reset Test User",
            email=f"reset-{suffix}@example.com",
            password_hash=hash_password(self.old_password),
            role=UserRole.admin_manager,
            is_active=True,
        )
        self.other_user = User(
            full_name="Other Reset Test User",
            email=f"other-reset-{suffix}@example.com",
            password_hash=hash_password(self.old_password),
            role=UserRole.admin_manager,
            is_active=True,
        )

        self.db.add_all([self.user, self.other_user])
        self.db.flush()

        self.raw_token = generate_password_reset_token()
        self.other_raw_token = generate_password_reset_token()

        self.token = PasswordResetToken(
            user_id=self.user.id,
            token_hash=hash_password_reset_token(self.raw_token),
            created_at=now,
            expires_at=now + timedelta(minutes=30),
        )

        self.second_token = PasswordResetToken(
            user_id=self.user.id,
            token_hash=hash_password_reset_token(
                self.other_raw_token
            ),
            created_at=now,
            expires_at=now + timedelta(minutes=30),
        )

        self.other_user_token = PasswordResetToken(
            user_id=self.other_user.id,
            token_hash=hash_password_reset_token(
                generate_password_reset_token()
            ),
            created_at=now,
            expires_at=now + timedelta(minutes=30),
        )

        self.sessions = [
            AuthSession(
                user_id=self.user.id,
                token_hash=hash_session_token(
                    generate_session_token()
                ),
                created_at=now,
                expires_at=now + timedelta(hours=8),
            )
            for _ in range(2)
        ]

        self.other_user_session = AuthSession(
            user_id=self.other_user.id,
            token_hash=hash_session_token(generate_session_token()),
            created_at=now,
            expires_at=now + timedelta(hours=8),
        )

        self.db.add_all([
            self.token,
            self.second_token,
            self.other_user_token,
            *self.sessions,
            self.other_user_session,
        ])

        # Commit only the savepoint; cleanup rolls back the outer
        # transaction, including subsequent service commits.
        self.db.commit()

    def rollback_transaction(self):
        if self.transaction.is_active:
            self.transaction.rollback()

    def confirm(self, token=None):
        return confirm_password_reset(
            db=self.db,
            data=PasswordResetConfirm(
                token=self.raw_token if token is None else token,
                new_password=self.new_password,
            ),
        )

    def test_reset_revokes_sessions_and_other_links(self):
        self.confirm()

        self.db.refresh(self.user)
        self.db.refresh(self.token)
        self.db.refresh(self.second_token)

        self.assertTrue(
            verify_password(
                self.new_password,
                self.user.password_hash,
            )
        )
        self.assertFalse(
            verify_password(
                self.old_password,
                self.user.password_hash,
            )
        )

        self.assertIsNotNone(self.token.used_at)
        self.assertIsNotNone(self.second_token.used_at)

        for session in self.sessions:
            self.db.refresh(session)
            self.assertIsNotNone(session.revoked_at)

        # Another account must remain untouched.
        self.db.refresh(self.other_user)
        self.db.refresh(self.other_user_token)
        self.db.refresh(self.other_user_session)

        self.assertTrue(
            verify_password(
                self.old_password,
                self.other_user.password_hash,
            )
        )
        self.assertIsNone(self.other_user_token.used_at)
        self.assertIsNone(self.other_user_session.revoked_at)

    def test_used_and_invalidated_links_cannot_be_reused(self):
        self.confirm()

        for token in (self.raw_token, self.other_raw_token):
            with self.subTest(token_type=(
                "used" if token == self.raw_token else "invalidated"
            )):
                with self.assertRaises(HTTPException) as caught:
                    self.confirm(token)

                self.assertEqual(caught.exception.status_code, 400)

        self.db.refresh(self.user)
        self.assertTrue(
            verify_password(
                self.new_password,
                self.user.password_hash,
            )
        )

    def test_expired_token_leaves_account_unchanged(self):
        now = datetime.now(timezone.utc)

        # Preserve the database rule: expiry must follow creation.
        self.token.created_at = now - timedelta(hours=1)
        self.token.expires_at = now - timedelta(minutes=1)
        self.db.commit()

        with self.assertRaises(HTTPException) as caught:
            self.confirm()

        self.assertEqual(caught.exception.status_code, 400)

        self.db.refresh(self.user)
        self.db.refresh(self.token)

        self.assertTrue(
            verify_password(
                self.old_password,
                self.user.password_hash,
            )
        )
        self.assertIsNone(self.token.used_at)

        for session in self.sessions:
            self.db.refresh(session)
            self.assertIsNone(session.revoked_at)


if __name__ == "__main__":
    unittest.main()