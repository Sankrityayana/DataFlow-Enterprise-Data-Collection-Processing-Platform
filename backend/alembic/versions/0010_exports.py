"""create exports

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "exports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=True),
        sa.Column("format", sa.String(length=8), nullable=False),
        sa.Column("classification", sa.String(length=12), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("storage_reference", sa.String(length=300), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("format IN ('CSV', 'JSON')", name="ck_exports_export_format_allowed"),
        sa.CheckConstraint(
            "classification IN ('', 'VALID', 'CORRECTED', 'QUARANTINED', 'REJECTED')",
            name="ck_exports_export_classification_allowed",
        ),
        sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_exports_dataset_id"), "exports", ["dataset_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_exports_dataset_id"), table_name="exports")
    op.drop_table("exports")
