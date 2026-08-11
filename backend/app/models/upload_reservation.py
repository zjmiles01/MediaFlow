import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from app.models.workspace import Workspace


class UploadReservation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "upload_reservations"
    __table_args__ = (
        CheckConstraint("declared_size >= 0", name="declared_size_non_negative"),
        Index("ix_upload_reservations_workspace_id_expires_at", "workspace_id", "expires_at"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    storage_key: Mapped[str] = mapped_column(String(1024), unique=True, nullable=False)
    original_name: Mapped[str] = mapped_column(String(512), nullable=False)
    declared_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(index=True, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(nullable=True)

    workspace: Mapped[Workspace] = relationship()
