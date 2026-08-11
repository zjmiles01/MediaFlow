"""durable conversion jobs

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversion_jobs",
        sa.Column(
            "queued_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
    )
    op.add_column("conversion_jobs", sa.Column("claimed_at", sa.DateTime(timezone=True)))
    op.add_column("conversion_jobs", sa.Column("heartbeat_at", sa.DateTime(timezone=True)))
    op.add_column("conversion_jobs", sa.Column("progress_percent", sa.Float()))
    op.add_column(
        "conversion_jobs",
        sa.Column("progress_stage", sa.String(length=32), server_default="queued", nullable=False),
    )
    op.add_column(
        "conversion_jobs",
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "conversion_jobs",
        sa.Column("max_attempts", sa.Integer(), server_default="3", nullable=False),
    )
    op.add_column("conversion_jobs", sa.Column("next_attempt_at", sa.DateTime(timezone=True)))
    op.add_column("conversion_jobs", sa.Column("cancel_requested_at", sa.DateTime(timezone=True)))
    op.add_column("conversion_jobs", sa.Column("worker_id", sa.String(length=128)))
    op.add_column("conversion_jobs", sa.Column("failure_code", sa.String(length=64)))
    op.create_check_constraint(
        "ck_conversion_jobs_progress_percent_range",
        "conversion_jobs",
        "progress_percent IS NULL OR (progress_percent >= 0 AND progress_percent <= 100)",
    )
    op.create_check_constraint(
        "ck_conversion_jobs_attempt_count_non_negative", "conversion_jobs", "attempt_count >= 0"
    )
    op.create_check_constraint(
        "ck_conversion_jobs_max_attempts_positive", "conversion_jobs", "max_attempts > 0"
    )
    op.create_index(
        "ix_conversion_jobs_queue",
        "conversion_jobs",
        ["status", "next_attempt_at", "queued_at"],
    )
    op.create_index(
        "uq_conversion_outputs_job_id",
        "conversion_outputs",
        ["conversion_job_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_conversion_outputs_job_id", table_name="conversion_outputs")
    op.drop_index("ix_conversion_jobs_queue", table_name="conversion_jobs")
    op.drop_constraint("ck_conversion_jobs_max_attempts_positive", "conversion_jobs", type_="check")
    op.drop_constraint(
        "ck_conversion_jobs_attempt_count_non_negative", "conversion_jobs", type_="check"
    )
    op.drop_constraint(
        "ck_conversion_jobs_progress_percent_range", "conversion_jobs", type_="check"
    )
    for name in (
        "failure_code",
        "worker_id",
        "cancel_requested_at",
        "next_attempt_at",
        "max_attempts",
        "attempt_count",
        "progress_stage",
        "progress_percent",
        "heartbeat_at",
        "claimed_at",
        "queued_at",
    ):
        op.drop_column("conversion_jobs", name)
