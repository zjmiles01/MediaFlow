from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import StorageDeletionError
from app.models import MediaFile, MediaFileStatus, Workspace
from app.storage import Storage, StorageError


async def delete_workspace(db: AsyncSession, storage: Storage, workspace: Workspace) -> int:
    files = list(await db.scalars(select(MediaFile).where(MediaFile.workspace_id == workspace.id)))
    deleted = 0
    for media_file in files:
        try:
            deleted += int(await storage.delete(media_file.storage_key))
            media_file.status = MediaFileStatus.DELETED
        except (OSError, StorageError) as exc:
            await db.commit()
            raise StorageDeletionError(detail=str(exc)) from None
    await db.delete(workspace)
    await db.commit()
    return deleted
