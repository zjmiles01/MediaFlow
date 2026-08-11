"""direct upload reservations

Revision ID: 0005
Revises: 0004
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "upload_reservations",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("storage_key", sa.String(length=1024), nullable=False),
        sa.Column("original_name", sa.String(length=512), nullable=False),
        sa.Column("declared_size", sa.BigInteger(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "declared_size >= 0", name=op.f("ck_upload_reservations_declared_size_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_upload_reservations_workspace_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_upload_reservations")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_upload_reservations_storage_key")),
    )
    op.create_index(
        "ix_upload_reservations_workspace_id_expires_at",
        "upload_reservations",
        ["workspace_id", "expires_at"],
    )
    op.create_index(
        op.f("ix_upload_reservations_expires_at"), "upload_reservations", ["expires_at"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_upload_reservations_expires_at"), table_name="upload_reservations")
    op.drop_index(
        "ix_upload_reservations_workspace_id_expires_at", table_name="upload_reservations"
    )
    op.drop_table("upload_reservations")
