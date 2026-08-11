import logging
import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    DirectUploadUnavailableError,
    EmptyUploadError,
    FileTooLargeError,
    MediaFlowError,
    UploadAlreadyCompletedError,
    UploadExpiredError,
    UploadIncompleteError,
    UploadNotFoundError,
    UploadSizeMismatchError,
)
from app.media.identify import SourceIdentity, identify_source
from app.models import MediaFile, UploadReservation, Workspace
from app.models.mixins import as_utc, utcnow
from app.services.media_files import build_source_file
from app.services.quotas import ensure_room, lock_workspace
from app.services.temporary_workspace import get_folder
from app.storage import PresignedUpload, ScratchSpace, Storage, upload_key

logger = logging.getLogger(__name__)


async def begin_upload(
    db: AsyncSession,
    storage: Storage,
    settings: Settings,
    workspace: Workspace,
    *,
    original_name: str,
    declared_size: int,
) -> tuple[UploadReservation, PresignedUpload]:
    if not storage.supports_presigned_upload:
        raise DirectUploadUnavailableError
    if declared_size <= 0:
        raise EmptyUploadError
    if declared_size > settings.max_upload_bytes:
        raise FileTooLargeError(
            f"The file is larger than the {settings.max_upload_bytes} byte limit."
        )

    await lock_workspace(db, workspace.id)
    await ensure_room(db, workspace.id, settings, declared_size)

    reservation_id = uuid.uuid4()
    reservation = UploadReservation(
        id=reservation_id,
        workspace_id=workspace.id,
        storage_key=upload_key(workspace.id, reservation_id, original_name),
        original_name=original_name,
        declared_size=declared_size,
        expires_at=utcnow() + timedelta(minutes=settings.upload_reservation_ttl_minutes),
    )
    db.add(reservation)
    await db.commit()

    instructions = await storage.presign_upload(
        reservation.storage_key, content_length=declared_size
    )
    if instructions is None:
        raise DirectUploadUnavailableError
    return reservation, instructions


async def complete_upload(
    db: AsyncSession,
    storage: Storage,
    scratch: ScratchSpace,
    settings: Settings,
    workspace: Workspace,
    upload_id: uuid.UUID,
    folder_id: uuid.UUID | None,
) -> MediaFile:
    # locking serialises concurrent completions of the same reservation
    reservation = await db.scalar(
        select(UploadReservation)
        .where(
            UploadReservation.id == upload_id,
            UploadReservation.workspace_id == workspace.id,
        )
        .with_for_update()
    )
    if reservation is None:
        raise UploadNotFoundError
    if reservation.completed_at is not None:
        raise UploadAlreadyCompletedError
    if as_utc(reservation.expires_at) <= utcnow():
        await _discard(db, storage, reservation)
        raise UploadExpiredError
    if folder_id is not None:
        await get_folder(db, workspace, folder_id)

    info = await storage.head(reservation.storage_key)
    if info is None:
        raise UploadIncompleteError
    if info.size_bytes == 0:
        await _discard(db, storage, reservation)
        raise EmptyUploadError
    if info.size_bytes != reservation.declared_size:
        await _discard(db, storage, reservation)
        raise UploadSizeMismatchError
    if info.size_bytes > settings.max_upload_bytes:
        await _discard(db, storage, reservation)
        raise FileTooLargeError

    try:
        identity = await _identify_object(storage, scratch, settings, reservation)
    except MediaFlowError:
        await _discard(db, storage, reservation)
        raise

    try:
        await lock_workspace(db, workspace.id)
        await ensure_room(
            db, workspace.id, settings, info.size_bytes, exclude_reservation=reservation.id
        )
    except MediaFlowError:
        await db.rollback()
        await _discard(db, storage, reservation)
        raise

    media_file = build_source_file(
        workspace_id=workspace.id,
        folder_id=folder_id,
        original_name=reservation.original_name,
        storage_key=reservation.storage_key,
        identity=identity,
        size_bytes=info.size_bytes,
        expires_at=workspace.expires_at,
    )
    db.add(media_file)
    reservation.completed_at = utcnow()
    workspace.updated_at = utcnow()
    try:
        await db.commit()
    except IntegrityError:
        # the unique storage key is the last line of defence against a duplicate completion
        await db.rollback()
        raise UploadAlreadyCompletedError from None
    return media_file


async def _identify_object(
    storage: Storage, scratch: ScratchSpace, settings: Settings, reservation: UploadReservation
) -> SourceIdentity:
    local = storage.local_path(reservation.storage_key)
    if local is not None:
        return await identify_source(settings, local, original_name=reservation.original_name)
    await scratch.ensure_capacity(reservation.declared_size)
    async with scratch.file(Path(reservation.original_name).suffix) as path:
        await storage.download_to(reservation.storage_key, path)
        return await identify_source(settings, path, original_name=reservation.original_name)


async def _discard(db: AsyncSession, storage: Storage, reservation: UploadReservation) -> None:
    await storage.delete(reservation.storage_key)
    await db.delete(reservation)
    await db.commit()
