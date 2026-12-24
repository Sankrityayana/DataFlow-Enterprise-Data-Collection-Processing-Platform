"""create processed records and transformation logs

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "processed_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("raw_record_id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("processed_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("classification", sa.String(length=12), nullable=False),
        sa.Column("reason", sa.String(length=300), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "classification IN ('VALID', 'CORRECTED', 'QUARANTINED', 'REJECTED')",
            name="ck_processed_records_classification_allowed",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_processed_records_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["ingestion_jobs.id"],
            name="fk_processed_records_job_id_ingestion_jobs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["raw_record_id"],
            ["raw_records.id"],
            name="fk_processed_records_raw_record_id_raw_records",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_processed_records"),
        sa.UniqueConstraint("job_id", "raw_record_id", name="uq_processed_records_job_raw_record"),
    )
    op.create_index("ix_processed_records_classification", "processed_records", ["classification"])
    op.create_index("ix_processed_records_dataset_id", "processed_records", ["dataset_id"])
    op.create_index("ix_processed_records_job_id", "processed_records", ["job_id"])
    op.create_index("ix_processed_records_raw_record_id", "processed_records", ["raw_record_id"])

    op.create_table(
        "transformation_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("raw_record_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("field_name", sa.String(length=200), nullable=False),
        sa.Column("original_value", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("corrected_value", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("rule_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["ingestion_jobs.id"],
            name="fk_transformation_logs_job_id_ingestion_jobs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["raw_record_id"],
            ["raw_records.id"],
            name="fk_transformation_logs_raw_record_id_raw_records",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["rule_id"],
            ["cleaning_rules.id"],
            name="fk_transformation_logs_rule_id_cleaning_rules",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_transformation_logs"),
    )
    op.create_index("ix_transformation_logs_job_id", "transformation_logs", ["job_id"])
    op.create_index(
        "ix_transformation_logs_raw_record_id", "transformation_logs", ["raw_record_id"]
    )
    op.create_index("ix_transformation_logs_rule_id", "transformation_logs", ["rule_id"])


def downgrade() -> None:
    op.drop_index("ix_transformation_logs_rule_id", table_name="transformation_logs")
    op.drop_index("ix_transformation_logs_raw_record_id", table_name="transformation_logs")
    op.drop_index("ix_transformation_logs_job_id", table_name="transformation_logs")
    op.drop_table("transformation_logs")
    op.drop_index("ix_processed_records_raw_record_id", table_name="processed_records")
    op.drop_index("ix_processed_records_job_id", table_name="processed_records")
    op.drop_index("ix_processed_records_dataset_id", table_name="processed_records")
    op.drop_index("ix_processed_records_classification", table_name="processed_records")
    op.drop_table("processed_records")
