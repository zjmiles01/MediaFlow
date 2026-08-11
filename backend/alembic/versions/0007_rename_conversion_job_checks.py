"""align conversion job check constraint names with the naming convention

Revision ID: 0007
Revises: 0006
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 0004 passed names that already carried the convention prefix, so the DB names were doubled
RENAMES = (
    (
        "ck_conversion_jobs_ck_conversion_jobs_attempt_count_non_3175",
        "ck_conversion_jobs_attempt_count_non_negative",
    ),
    (
        "ck_conversion_jobs_ck_conversion_jobs_max_attempts_positive",
        "ck_conversion_jobs_max_attempts_positive",
    ),
    (
        "ck_conversion_jobs_ck_conversion_jobs_progress_percent_range",
        "ck_conversion_jobs_progress_percent_range",
    ),
)


def _rename(pairs: Sequence[tuple[str, str]]) -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for old, new in pairs:
        op.execute(
            f'ALTER TABLE conversion_jobs RENAME CONSTRAINT "{old}" TO "{new}"'  # noqa: S608
        )


def upgrade() -> None:
    _rename(RENAMES)


def downgrade() -> None:
    _rename([(new, old) for old, new in RENAMES])
