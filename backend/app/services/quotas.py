import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import WorkspaceFileLimitError, WorkspaceStorageLimitError
from app.models import MediaFile, MediaFileStatus, UploadReservation, Workspace
from app.models.mixins import utcnow


async def lock_workspace(db: AsyncSession, workspace_id: uuid.UUID) -> None:
    await db.execute(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())


async def committed_usage(db: AsyncSession, workspace_id: uuid.UUID) -> tuple[int, int]:
    row = (
        await db.execute(
            select(
                func.count(MediaFile.id), func.coalesce(func.sum(MediaFile.size_bytes), 0)
            ).where(
                MediaFile.workspace_id == workspace_id,
                MediaFile.status != MediaFileStatus.DELETED,
            )
        )
    ).one()
    return int(row[0]), int(row[1])


async def reserved_usage(
    db: AsyncSession, workspace_id: uuid.UUID, *, exclude_id: uuid.UUID | None = None
) -> tuple[int, int]:
    query = select(
        func.count(UploadReservation.id),
        func.coalesce(func.sum(UploadReservation.declared_size), 0),
    ).where(
        UploadReservation.workspace_id == workspace_id,
        UploadReservation.completed_at.is_(None),
        UploadReservation.expires_at > utcnow(),
    )
    if exclude_id is not None:
        query = query.where(UploadReservation.id != exclude_id)
    row = (await db.execute(query)).one()
    return int(row[0]), int(row[1])


async def ensure_room(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    settings: Settings,
    incoming_bytes: int,
    *,
    exclude_reservation: uuid.UUID | None = None,
) -> None:
    files, stored = await committed_usage(db, workspace_id)
    pending, reserved = await reserved_usage(db, workspace_id, exclude_id=exclude_reservation)
    if files + pending >= settings.max_files_per_workspace:
        raise WorkspaceFileLimitError
    if stored + reserved + incoming_bytes > settings.max_workspace_bytes:
        raise WorkspaceStorageLimitError
