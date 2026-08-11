import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.anonymous_session import AnonymousSession
from app.models.enums import WorkspaceType, workspace_type_enum
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from app.models.user import User

if TYPE_CHECKING:
    from app.models.conversion import ConversionJob
    from app.models.folder import Folder
    from app.models.media_file import MediaFile

OWNERSHIP_RULE = """
(workspace_type = 'quick'
     AND owner_id IS NULL AND anonymous_session_id IS NULL AND expires_at IS NOT NULL)
OR (workspace_type = 'temporary'
     AND owner_id IS NULL AND anonymous_session_id IS NOT NULL AND expires_at IS NOT NULL)
OR (workspace_type = 'persistent'
     AND owner_id IS NOT NULL AND anonymous_session_id IS NULL AND expires_at IS NULL)
"""


class Workspace(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "workspaces"
    __table_args__ = (
        CheckConstraint(OWNERSHIP_RULE, name="ownership"),
        Index("ix_workspaces_owner_id_created_at", "owner_id", "created_at"),
    )

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    workspace_type: Mapped[WorkspaceType] = mapped_column(workspace_type_enum, nullable=False)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    anonymous_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("anonymous_sessions.id", ondelete="CASCADE"), index=True, nullable=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(index=True, nullable=True)

    owner: Mapped[User | None] = relationship(back_populates="workspaces")
    anonymous_session: Mapped[AnonymousSession | None] = relationship(back_populates="workspaces")

    folders: Mapped[list["Folder"]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan", passive_deletes=True
    )
    media_files: Mapped[list["MediaFile"]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan", passive_deletes=True
    )
    conversion_jobs: Mapped[list["ConversionJob"]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan", passive_deletes=True
    )
