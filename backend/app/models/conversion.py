import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import ConversionStatus, conversion_status_enum
from app.models.media_file import MediaFile
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin, utcnow
from app.models.workspace import Workspace

TERMINAL_STATE_RULE = """
(status IN ('completed', 'failed', 'cancelled') AND completed_at IS NOT NULL)
OR (status NOT IN ('completed', 'failed', 'cancelled') AND completed_at IS NULL)
"""


class ConversionJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "conversion_jobs"
    __table_args__ = (
        # a job may only convert a file from its own workspace
        ForeignKeyConstraint(
            ["source_file_id", "workspace_id"],
            ["media_files.id", "media_files.workspace_id"],
            name="fk_conversion_jobs_source_file",
            ondelete="CASCADE",
        ),
        CheckConstraint(TERMINAL_STATE_RULE, name="completed_at_matches_status"),
        CheckConstraint(
            "status <> 'failed' OR error_message IS NOT NULL", name="failed_requires_error"
        ),
        CheckConstraint(
            "progress_percent IS NULL OR (progress_percent >= 0 AND progress_percent <= 100)",
            name="progress_percent_range",
        ),
        CheckConstraint("attempt_count >= 0", name="attempt_count_non_negative"),
        CheckConstraint("max_attempts > 0", name="max_attempts_positive"),
        Index("ix_conversion_jobs_workspace_id_created_at", "workspace_id", "created_at"),
        Index("ix_conversion_jobs_status_created_at", "status", "created_at"),
        Index(
            "ix_conversion_jobs_queue",
            "status",
            "next_attempt_at",
            "queued_at",
        ),
        Index(
            "uq_conversion_jobs_active_target",
            "source_file_id",
            "target_format",
            unique=True,
            postgresql_where=text("status IN ('pending', 'processing')"),
            sqlite_where=text("status IN ('pending', 'processing')"),
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    source_file_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    target_format: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[ConversionStatus] = mapped_column(
        conversion_status_enum, default=ConversionStatus.PENDING, nullable=False
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    queued_at: Mapped[datetime] = mapped_column(default=utcnow, server_default=func.now())
    claimed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(nullable=True)
    progress_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    progress_stage: Mapped[str] = mapped_column(
        String(32), default="queued", server_default="queued", nullable=False
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer, default=3, server_default="3", nullable=False
    )
    next_attempt_at: Mapped[datetime | None] = mapped_column(nullable=True)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(nullable=True)
    worker_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(64), nullable=True)

    workspace: Mapped[Workspace] = relationship(back_populates="conversion_jobs")
    source_file: Mapped[MediaFile] = relationship(
        back_populates="source_of_jobs",
        primaryjoin="ConversionJob.source_file_id == MediaFile.id",
        foreign_keys="ConversionJob.source_file_id",
    )
    outputs: Mapped[list["ConversionOutput"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", passive_deletes=True
    )


class ConversionOutput(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "conversion_outputs"
    __table_args__ = (
        UniqueConstraint(
            "conversion_job_id", "media_file_id", name="uq_conversion_outputs_job_media_file"
        ),
        Index("uq_conversion_outputs_job_id", "conversion_job_id", unique=True),
    )

    conversion_job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversion_jobs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    media_file_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("media_files.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        default=utcnow, server_default=func.now(), nullable=False
    )

    job: Mapped[ConversionJob] = relationship(back_populates="outputs")
    media_file: Mapped[MediaFile] = relationship(back_populates="conversion_output")
