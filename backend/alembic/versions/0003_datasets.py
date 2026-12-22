"""create datasets, schemas and permissions

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "datasets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("source_type", sa.String(length=10), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("current_schema_version", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "source_type IN ('CSV', 'JSON', 'API')", name="ck_datasets_source_type_allowed"
        ),
        sa.CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name="ck_datasets_status_allowed"),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_datasets_owner_id_users", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_datasets"),
        sa.UniqueConstraint("owner_id", "name", name="uq_datasets_owner_name"),
    )
    op.create_index("ix_datasets_owner_id", "datasets", ["owner_id"])

    op.create_table(
        "dataset_schemas",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("definition", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_dataset_schemas_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_dataset_schemas_created_by_users"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dataset_schemas"),
        sa.UniqueConstraint("dataset_id", "version", name="uq_dataset_schemas_dataset_version"),
    )
    op.create_index("ix_dataset_schemas_dataset_id", "dataset_schemas", ["dataset_id"])

    op.create_table(
        "dataset_permissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("level", sa.String(length=10), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "level IN ('VIEW', 'MANAGE')", name="ck_dataset_permissions_level_allowed"
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_dataset_permissions_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_dataset_permissions_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dataset_permissions"),
        sa.UniqueConstraint("dataset_id", "user_id", name="uq_dataset_permissions_dataset_user"),
    )
    op.create_index("ix_dataset_permissions_dataset_id", "dataset_permissions", ["dataset_id"])
    op.create_index("ix_dataset_permissions_user_id", "dataset_permissions", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_dataset_permissions_user_id", table_name="dataset_permissions")
    op.drop_index("ix_dataset_permissions_dataset_id", table_name="dataset_permissions")
    op.drop_table("dataset_permissions")
    op.drop_index("ix_dataset_schemas_dataset_id", table_name="dataset_schemas")
    op.drop_table("dataset_schemas")
    op.drop_index("ix_datasets_owner_id", table_name="datasets")
    op.drop_table("datasets")
