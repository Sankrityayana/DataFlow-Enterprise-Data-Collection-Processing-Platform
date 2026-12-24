"""create cleaning rules

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cleaning_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("rule_name", sa.String(length=120), nullable=False),
        sa.Column("field_name", sa.String(length=200), nullable=False),
        sa.Column("operation", sa.String(length=30), nullable=False),
        sa.Column("configuration", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "operation IN ('trim', 'collapse_spaces', 'case', 'date_format', 'value_map', "
            "'default_value', 'type_convert', 'dedupe')",
            name="ck_cleaning_rules_operation_allowed",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_cleaning_rules_created_by_users"
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_cleaning_rules_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_cleaning_rules"),
    )
    op.create_index("ix_cleaning_rules_dataset_id", "cleaning_rules", ["dataset_id"])


def downgrade() -> None:
    op.drop_index("ix_cleaning_rules_dataset_id", table_name="cleaning_rules")
    op.drop_table("cleaning_rules")
