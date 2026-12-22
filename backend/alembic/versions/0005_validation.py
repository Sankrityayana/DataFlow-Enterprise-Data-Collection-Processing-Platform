"""create validation issues and record outcomes

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ingestion_jobs",
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "raw_records", sa.Column("validation_status", sa.String(length=10), nullable=True)
    )
    op.create_index("ix_raw_records_validation_status", "raw_records", ["validation_status"])

    op.create_table(
        "validation_issues",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("raw_record_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("field_name", sa.String(length=200), nullable=False),
        sa.Column("error_code", sa.String(length=50), nullable=False),
        sa.Column("severity", sa.String(length=10), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("original_value", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "severity IN ('ERROR', 'WARNING')", name="ck_validation_issues_severity_allowed"
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["ingestion_jobs.id"],
            name="fk_validation_issues_job_id_ingestion_jobs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["raw_record_id"],
            ["raw_records.id"],
            name="fk_validation_issues_raw_record_id_raw_records",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_validation_issues"),
    )
    op.create_index("ix_validation_issues_error_code", "validation_issues", ["error_code"])
    op.create_index("ix_validation_issues_job_id", "validation_issues", ["job_id"])
    op.create_index("ix_validation_issues_raw_record_id", "validation_issues", ["raw_record_id"])


def downgrade() -> None:
    op.drop_index("ix_validation_issues_raw_record_id", table_name="validation_issues")
    op.drop_index("ix_validation_issues_job_id", table_name="validation_issues")
    op.drop_index("ix_validation_issues_error_code", table_name="validation_issues")
    op.drop_table("validation_issues")
    op.drop_index("ix_raw_records_validation_status", table_name="raw_records")
    op.drop_column("raw_records", "validation_status")
    op.drop_column("ingestion_jobs", "schema_version")
