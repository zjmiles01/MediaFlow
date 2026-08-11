import uuid
from dataclasses import dataclass, field

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import FileHasOutputsError, MediaFlowError, TooManyFilesError
from app.media.filenames import sanitize_filename
from app.media.identify import identify_source
from app.models import MediaFile, MediaFileKind, Workspace
from app.models.mixins import utcnow
from app.services.media_files import (
    build_source_file,
    output_files_for_source,
    store_source_object,
)
from app.services.quotas import ensure_room, lock_workspace
from app.services.temporary_workspace import get_folder
from app.services.uploads import staged_upload
from app.storage import ScratchSpace, Storage


@dataclass(slots=True)
class RejectedUpload:
    filename: str
    code: str
    message: str


@dataclass(slots=True)
class UploadResult:
    accepted: list[MediaFile] = field(default_factory=list)
    rejected: list[RejectedUpload] = field(default_factory=list)


async def upload_files(
    db: AsyncSession,
    storage: Storage,
    scratch: ScratchSpace,
    settings: Settings,
    workspace: Workspace,
    uploads: list[UploadFile],
    folder_id: uuid.UUID | None,
) -> UploadResult:
    if len(uploads) > settings.max_files_per_upload:
        raise TooManyFilesError(f"Upload at most {settings.max_files_per_upload} files at a time.")
    if folder_id is not None:
        await get_folder(db, workspace, folder_id)
    await ensure_room(db, workspace.id, settings, 0)

    result = UploadResult()
    for upload in uploads:
        name = upload.filename or "upload"
        try:
            media_file = await _store_one(
                db, storage, scratch, settings, workspace, upload, folder_id
            )
        except MediaFlowError as error:
            result.rejected.append(RejectedUpload(name, error.code, error.message))
            continue
        result.accepted.append(media_file)

    if result.accepted:
        workspace.updated_at = utcnow()
        await db.commit()
    return result


async def _store_one(
    db: AsyncSession,
    storage: Storage,
    scratch: ScratchSpace,
    settings: Settings,
    workspace: Workspace,
    upload: UploadFile,
    folder_id: uuid.UUID | None,
) -> MediaFile:
    original_name = upload.filename or "upload"
    async with staged_upload(
        upload.read, original_name, max_bytes=settings.max_upload_bytes, scratch=scratch
    ) as staged:
        identity = await identify_source(settings, staged.path, original_name=staged.original_name)
        storage_key = await store_source_object(
            storage,
            workspace_id=workspace.id,
            path=staged.path,
            original_name=staged.original_name,
        )

    await lock_workspace(db, workspace.id)
    try:
        await ensure_room(db, workspace.id, settings, staged.size_bytes)
    except MediaFlowError:
        # committing the read-only transaction releases the row lock without expiring earlier files
        await db.commit()
        await storage.delete(storage_key)
        raise

    media_file = build_source_file(
        workspace_id=workspace.id,
        folder_id=folder_id,
        original_name=staged.original_name,
        storage_key=storage_key,
        identity=identity,
        size_bytes=staged.size_bytes,
        expires_at=workspace.expires_at,
    )
    db.add(media_file)
    try:
        await db.commit()
    except BaseException:
        await db.rollback()
        await storage.delete(storage_key)
        raise
    return media_file


async def update_file(
    db: AsyncSession,
    workspace: Workspace,
    media_file: MediaFile,
    *,
    display_name: str | None,
    folder_id: uuid.UUID | None,
    move: bool,
) -> MediaFile:
    if display_name is not None:
        media_file.display_name = sanitize_filename(display_name)
    if move:
        if folder_id is not None:
            await get_folder(db, workspace, folder_id)
        media_file.folder_id = folder_id
    workspace.updated_at = utcnow()
    await db.commit()
    return media_file


async def delete_file(
    db: AsyncSession, storage: Storage, media_file: MediaFile, *, cascade: bool
) -> int:
    keys = [media_file.storage_key]
    if media_file.kind is MediaFileKind.SOURCE:
        outputs = await output_files_for_source(db, media_file)
        if outputs and not cascade:
            raise FileHasOutputsError(
                f"This file has {len(outputs)} converted output(s). "
                "Confirm a cascading delete to remove them too."
            )
        keys.extend(output.storage_key for output in outputs)
        for output in outputs:
            await db.delete(output)

    deleted = 0
    for key in keys:
        deleted += int(await storage.delete(key))
    workspace = await db.get(Workspace, media_file.workspace_id)
    await db.delete(media_file)
    if workspace is not None:
        workspace.updated_at = utcnow()
    await db.commit()
    return deleted
