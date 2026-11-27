"""Add blocker notification context without changing existing targets."""
from alembic import op
import sqlalchemy as sa
revision = "20261127_blocker_notifications"
down_revision = "fbe15e2ea7c3"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("notifications", sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True))
    op.add_column("notifications", sa.Column("blocker_id", sa.Integer(), sa.ForeignKey("blockers.id"), nullable=True))
    op.create_index("ix_notifications_blocker_id", "notifications", ["blocker_id"])

def downgrade():
    op.drop_index("ix_notifications_blocker_id", table_name="notifications")
    op.drop_column("notifications", "blocker_id")
    op.drop_column("notifications", "actor_id")
