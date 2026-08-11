"""expand media types beyond audio and video

Revision ID: 0006
Revises: 0005
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_VALUES = ("spreadsheet", "presentation", "archive")


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for value in NEW_VALUES:
        op.execute(f"ALTER TYPE media_type ADD VALUE IF NOT EXISTS '{value}'")


def downgrade() -> None:
    # PostgreSQL cannot drop a value from an enum type; rebuilding it would rewrite media_files
    pass
