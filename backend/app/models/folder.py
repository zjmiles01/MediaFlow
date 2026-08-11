import uuid
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from app.models.workspace import Workspace

if TYPE_CHECKING:
    from app.models.media_file import MediaFile


class Folder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "folders"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_folders_id_workspace_id"),
        # composite parent key keeps every folder tree inside one workspace
        ForeignKeyConstraint(
            ["parent_id", "workspace_id"],
            ["folders.id", "folders.workspace_id"],
            name="fk_folders_parent",
            ondelete="CASCADE",
        ),
        CheckConstraint("parent_id IS NULL OR parent_id <> id", name="parent_not_self"),
        Index("ix_folders_workspace_id_parent_id", "workspace_id", "parent_id"),
        # split by nullability because NULL parent_id would otherwise defeat the unique index
        Index(
            "uq_folders_nested_name",
            "workspace_id",
            "parent_id",
            "name",
            unique=True,
            postgresql_where=text("parent_id IS NOT NULL"),
            sqlite_where=text("parent_id IS NOT NULL"),
        ),
        Index(
            "uq_folders_root_name",
            "workspace_id",
            "name",
            unique=True,
            postgresql_where=text("parent_id IS NULL"),
            sqlite_where=text("parent_id IS NULL"),
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    workspace: Mapped[Workspace] = relationship(back_populates="folders")
    parent: Mapped["Folder | None"] = relationship(
        back_populates="children",
        primaryjoin="Folder.parent_id == Folder.id",
        foreign_keys="Folder.parent_id",
        remote_side="Folder.id",
    )
    children: Mapped[list["Folder"]] = relationship(
        back_populates="parent",
        primaryjoin="Folder.parent_id == Folder.id",
        foreign_keys="Folder.parent_id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    media_files: Mapped[list["MediaFile"]] = relationship(
        back_populates="folder",
        primaryjoin="MediaFile.folder_id == Folder.id",
        foreign_keys="MediaFile.folder_id",
        passive_deletes=True,
    )
