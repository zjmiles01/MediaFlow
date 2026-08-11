import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import (
    MediaFileKind,
    MediaFileStatus,
    MediaType,
    media_file_kind_enum,
    media_file_status_enum,
    media_type_enum,
)
from app.models.folder import Folder
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from app.models.workspace import Workspace

if TYPE_CHECKING:
    from app.models.conversion import ConversionJob, ConversionOutput


class MediaFile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "media_files"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_media_files_id_workspace_id"),
        # a file may only live in a folder of its own workspace
        ForeignKeyConstraint(
            ["folder_id", "workspace_id"],
            ["folders.id", "folders.workspace_id"],
            name="fk_media_files_folder",
            ondelete="CASCADE",
        ),
        CheckConstraint("size_bytes >= 0", name="size_bytes_non_negative"),
        Index("ix_media_files_workspace_id_created_at", "workspace_id", "created_at"),
        Index("ix_media_files_workspace_id_folder_id", "workspace_id", "folder_id"),
        Index("ix_media_files_workspace_id_kind", "workspace_id", "kind"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    folder_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    original_name: Mapped[str] = mapped_column(String(512), nullable=False)
    display_name: Mapped[str] = mapped_column(String(512), nullable=False)
    kind: Mapped[MediaFileKind] = mapped_column(
        media_file_kind_enum, default=MediaFileKind.SOURCE, nullable=False
    )
    storage_key: Mapped[str] = mapped_column(String(1024), unique=True, nullable=False)
    media_type: Mapped[MediaType] = mapped_column(media_type_enum, nullable=False)
    detected_format: Mapped[str] = mapped_column(String(32), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    checksum: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    status: Mapped[MediaFileStatus] = mapped_column(
        media_file_status_enum, default=MediaFileStatus.PENDING, nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(index=True, nullable=True)

    workspace: Mapped[Workspace] = relationship(back_populates="media_files")
    folder: Mapped[Folder | None] = relationship(
        back_populates="media_files",
        primaryjoin="MediaFile.folder_id == Folder.id",
        foreign_keys="MediaFile.folder_id",
    )
    source_of_jobs: Mapped[list["ConversionJob"]] = relationship(
        back_populates="source_file",
        primaryjoin="ConversionJob.source_file_id == MediaFile.id",
        foreign_keys="ConversionJob.source_file_id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    conversion_output: Mapped["ConversionOutput | None"] = relationship(
        back_populates="media_file", cascade="all, delete-orphan", passive_deletes=True
    )
