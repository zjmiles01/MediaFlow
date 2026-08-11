"""temporary workspace file metadata

Revision ID: 0002
Revises: 0001
Create Date: 2026-08-03 20:41:59.707750
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

media_file_kind = sa.Enum("source", "output", name="media_file_kind")


def upgrade() -> None:
    bind = op.get_bind()
    media_file_kind.create(bind, checkfirst=True)

    op.add_column("media_files", sa.Column("display_name", sa.String(length=512), nullable=True))
    op.add_column("media_files", sa.Column("kind", media_file_kind, nullable=True))

    op.execute("UPDATE media_files SET display_name = original_name WHERE display_name IS NULL")
    op.execute(
        "UPDATE media_files SET kind = CASE"
        " WHEN id IN (SELECT media_file_id FROM conversion_outputs) THEN 'output'"
        " ELSE 'source' END::media_file_kind"
        " WHERE kind IS NULL"
    )

    op.alter_column("media_files", "display_name", nullable=False)
    op.alter_column("media_files", "kind", nullable=False)

    op.create_index(
        "ix_media_files_workspace_id_kind", "media_files", ["workspace_id", "kind"], unique=False
    )
    op.create_index(
        "uq_folders_nested_name",
        "folders",
        ["workspace_id", "parent_id", "name"],
        unique=True,
        postgresql_where=sa.text("parent_id IS NOT NULL"),
        sqlite_where=sa.text("parent_id IS NOT NULL"),
    )
    op.create_index(
        "uq_folders_root_name",
        "folders",
        ["workspace_id", "name"],
        unique=True,
        postgresql_where=sa.text("parent_id IS NULL"),
        sqlite_where=sa.text("parent_id IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_folders_root_name",
        table_name="folders",
        postgresql_where=sa.text("parent_id IS NULL"),
        sqlite_where=sa.text("parent_id IS NULL"),
    )
    op.drop_index(
        "uq_folders_nested_name",
        table_name="folders",
        postgresql_where=sa.text("parent_id IS NOT NULL"),
        sqlite_where=sa.text("parent_id IS NOT NULL"),
    )
    op.drop_index("ix_media_files_workspace_id_kind", table_name="media_files")
    op.drop_column("media_files", "kind")
    op.drop_column("media_files", "display_name")
    media_file_kind.drop(op.get_bind(), checkfirst=True)
