"""Consolidate daily reports per employee

Revision ID: fbe15e2ea7c3
Revises: aa830b18b922
Create Date: 2026-11-13 15:01:09.337752

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# Revision identifiers used by Alembic.
revision: str = "fbe15e2ea7c3"
down_revision: Union[str, Sequence[str], None] = "aa830b18b922"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# ============================================================
# DATA GUARD
#
# Requires empty reporting tables.
# Existing reporting records are never deleted automatically.
# ============================================================

def _require_empty_reporting_tables():
    connection = op.get_bind()

    # Hold these locks until the migration transaction finishes.
    connection.execute(
        sa.text(
            """
            LOCK TABLE
                report_requirements,
                daily_reports,
                report_revisions,
                report_entries,
                report_entry_reviews,
                report_contributions
            IN ACCESS EXCLUSIVE MODE
            """
        )
    )

    table_names = (
        "report_requirements",
        "daily_reports",
        "report_revisions",
        "report_entries",
        "report_entry_reviews",
        "report_contributions",
    )

    for name in table_names:
        table = sa.table(
            name,
            sa.column("id"),
        )

        existing_row = connection.execute(
            sa.select(table.c.id).limit(1)
        ).first()

        if existing_row is not None:
            raise RuntimeError(
                f"Migration stopped: {name} contains reporting data. "
                "Keep these records; a data-preserving migration "
                "is required."
            )

    return connection


# ============================================================
# UPGRADE
# One reporting requirement per employee per date.
# Project-specific general updates belong to report entries.
# ============================================================

def upgrade() -> None:
    connection = _require_empty_reporting_tables()

    # Discover the existing foreign-key name.
    foreign_keys = sa.inspect(connection).get_foreign_keys(
        "report_requirements"
    )

    project_keys = [
        foreign_key
        for foreign_key in foreign_keys
        if foreign_key["constrained_columns"] == ["project_id"]
    ]

    if len(project_keys) != 1 or not project_keys[0]["name"]:
        raise RuntimeError(
            "Could not identify the existing requirement "
            "project foreign key"
        )

    # --------------------------------------------------------
    # REPORT ENTRIES
    # --------------------------------------------------------

    op.add_column(
        "report_entries",
        sa.Column(
            "project_id",
            sa.Integer(),
            nullable=True,
        ),
    )

    op.create_foreign_key(
        "fk_report_entry_project",
        "report_entries",
        "projects",
        ["project_id"],
        ["id"],
    )

    op.create_index(
        "ix_report_entries_project_id",
        "report_entries",
        ["project_id"],
    )

    # A task entry derives its project through the task.
    # Direct project_id is for general project updates only.
    op.create_check_constraint(
        "ck_report_entry_target",
        "report_entries",
        "task_id IS NULL OR project_id IS NULL",
    )

    op.drop_index(
        "uq_report_general_entry",
        table_name="report_entries",
    )

    # One general daily entry per revision.
    op.create_index(
        "uq_report_general_entry",
        "report_entries",
        ["revision_id"],
        unique=True,
        postgresql_where=sa.text(
            "task_id IS NULL AND project_id IS NULL"
        ),
    )

    # One general update per project per revision.
    op.create_index(
        "uq_report_project_entry",
        "report_entries",
        ["revision_id", "project_id"],
        unique=True,
        postgresql_where=sa.text(
            "task_id IS NULL AND project_id IS NOT NULL"
        ),
    )

    # --------------------------------------------------------
    # REPORT REQUIREMENTS
    # --------------------------------------------------------

    op.drop_constraint(
        "uq_report_requirement",
        "report_requirements",
        type_="unique",
    )

    op.drop_constraint(
        project_keys[0]["name"],
        "report_requirements",
        type_="foreignkey",
    )

    op.drop_index(
        "ix_report_requirements_project_id",
        table_name="report_requirements",
    )

    op.drop_column(
        "report_requirements",
        "project_id",
    )

    op.create_unique_constraint(
        "uq_report_requirement",
        "report_requirements",
        ["user_id", "work_date"],
    )


# ============================================================
# DOWNGRADE
# Restore the earlier per-project reporting structure.
#
# Requires empty reporting tables to avoid splitting or
# discarding consolidated reports automatically.
# ============================================================

def downgrade() -> None:
    _require_empty_reporting_tables()

    # --------------------------------------------------------
    # RESTORE PROJECT-SPECIFIC REQUIREMENTS
    # --------------------------------------------------------

    op.drop_constraint(
        "uq_report_requirement",
        "report_requirements",
        type_="unique",
    )

    op.add_column(
        "report_requirements",
        sa.Column(
            "project_id",
            sa.Integer(),
            nullable=False,
        ),
    )

    op.create_foreign_key(
        "report_requirements_project_id_fkey",
        "report_requirements",
        "projects",
        ["project_id"],
        ["id"],
    )

    op.create_index(
        "ix_report_requirements_project_id",
        "report_requirements",
        ["project_id"],
    )

    op.create_unique_constraint(
        "uq_report_requirement",
        "report_requirements",
        ["user_id", "project_id", "work_date"],
    )

    # --------------------------------------------------------
    # RESTORE THE PREVIOUS REPORT-ENTRY STRUCTURE
    # --------------------------------------------------------

    op.drop_index(
        "uq_report_project_entry",
        table_name="report_entries",
    )

    op.drop_index(
        "uq_report_general_entry",
        table_name="report_entries",
    )

    op.create_index(
        "uq_report_general_entry",
        "report_entries",
        ["revision_id"],
        unique=True,
        postgresql_where=sa.text("task_id IS NULL"),
    )

    op.drop_constraint(
        "ck_report_entry_target",
        "report_entries",
        type_="check",
    )

    op.drop_index(
        "ix_report_entries_project_id",
        table_name="report_entries",
    )

    op.drop_constraint(
        "fk_report_entry_project",
        "report_entries",
        type_="foreignkey",
    )

    op.drop_column(
        "report_entries",
        "project_id",
    )