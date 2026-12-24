"""create quarantine records

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "quarantine_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("raw_record_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('PENDING_REVIEW', 'UNDER_INVESTIGATION', 'CORRECTED', "
            "'REJECTED', 'REPROCESSED')",
            name="ck_quarantine_records_quarantine_status_allowed",
        ),
        sa.ForeignKeyConstraint(["job_id"], ["ingestion_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["raw_record_id"], ["raw_records.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", "raw_record_id", name="quarantine_job_raw_record"),
    )
    op.create_index(
        op.f("ix_quarantine_records_raw_record_id"), "quarantine_records", ["raw_record_id"]
    )
    op.create_index(op.f("ix_quarantine_records_job_id"), "quarantine_records", ["job_id"])
    op.create_index(op.f("ix_quarantine_records_status"), "quarantine_records", ["status"])


def downgrade() -> None:
    op.drop_index(op.f("ix_quarantine_records_status"), table_name="quarantine_records")
    op.drop_index(op.f("ix_quarantine_records_job_id"), table_name="quarantine_records")
    op.drop_index(op.f("ix_quarantine_records_raw_record_id"), table_name="quarantine_records")
    op.drop_table("quarantine_records")
