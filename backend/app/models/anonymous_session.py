from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.workspace import Workspace


class AnonymousSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "anonymous_sessions"

    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(index=True, nullable=False)

    workspaces: Mapped[list["Workspace"]] = relationship(
        back_populates="anonymous_session", cascade="all, delete-orphan", passive_deletes=True
    )
