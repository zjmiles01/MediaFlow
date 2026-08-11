import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import (
    DuplicateFolderNameError,
    FolderNotEmptyError,
    InvalidFolderMoveError,
)
from app.models import Folder, MediaFile, Workspace
from app.models.mixins import utcnow
from app.services.temporary_workspace import clean_name, get_folder
from app.storage import Storage

DEFAULT_FOLDER_NAME = "New folder"


async def _assert_unique_name(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    parent_id: uuid.UUID | None,
    name: str,
    exclude_id: uuid.UUID | None = None,
) -> None:
    query = select(Folder.id).where(
        Folder.workspace_id == workspace_id,
        Folder.parent_id.is_(parent_id) if parent_id is None else Folder.parent_id == parent_id,
        Folder.name == name,
    )
    if exclude_id is not None:
        query = query.where(Folder.id != exclude_id)
    if await db.scalar(query) is not None:
        raise DuplicateFolderNameError


async def descendant_ids(db: AsyncSession, folder: Folder) -> set[uuid.UUID]:
    found = {folder.id}
    frontier = {folder.id}
    while frontier:
        children = set(
            await db.scalars(
                select(Folder.id).where(
                    Folder.workspace_id == folder.workspace_id, Folder.parent_id.in_(frontier)
                )
            )
        )
        frontier = children - found
        found |= frontier
    return found


async def create_folder(
    db: AsyncSession, workspace: Workspace, name: str | None, parent_id: uuid.UUID | None
) -> Folder:
    if parent_id is not None:
        await get_folder(db, workspace, parent_id)
    folder_name = clean_name(name, DEFAULT_FOLDER_NAME)
    await _assert_unique_name(db, workspace.id, parent_id, folder_name)

    folder = Folder(workspace_id=workspace.id, parent_id=parent_id, name=folder_name)
    db.add(folder)
    workspace.updated_at = utcnow()
    await db.commit()
    return folder


async def update_folder(
    db: AsyncSession,
    workspace: Workspace,
    folder: Folder,
    *,
    name: str | None,
    parent_id: uuid.UUID | None,
    move: bool,
) -> Folder:
    target_parent = folder.parent_id
    if move:
        if parent_id is not None:
            if parent_id in await descendant_ids(db, folder):
                raise InvalidFolderMoveError
            await get_folder(db, workspace, parent_id)
        target_parent = parent_id

    target_name = clean_name(name, folder.name) if name is not None else folder.name
    if target_parent != folder.parent_id or target_name != folder.name:
        await _assert_unique_name(
            db, workspace.id, target_parent, target_name, exclude_id=folder.id
        )

    folder.parent_id = target_parent
    folder.name = target_name
    workspace.updated_at = utcnow()
    await db.commit()
    return folder


async def delete_folder(
    db: AsyncSession, storage: Storage, workspace: Workspace, folder: Folder, *, recursive: bool
) -> int:
    subtree = await descendant_ids(db, folder)
    keys = list(
        await db.scalars(
            select(MediaFile.storage_key).where(
                MediaFile.workspace_id == workspace.id, MediaFile.folder_id.in_(subtree)
            )
        )
    )
    if not recursive and (len(subtree) > 1 or keys):
        raise FolderNotEmptyError

    deleted = 0
    for key in keys:
        deleted += int(await storage.delete(key))
    await db.delete(folder)
    workspace.updated_at = utcnow()
    await db.commit()
    return deleted
