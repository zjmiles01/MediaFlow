import uuid
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.media.filenames import sanitize_filename
from app.media.identify import SourceIdentity
from app.models import ConversionJob, ConversionOutput, MediaFile, MediaFileKind, MediaFileStatus
from app.models.enums import MediaType
from app.storage import Storage, source_key


async def store_source_object(
    storage: Storage, *, workspace_id: uuid.UUID, path: Path, original_name: str
) -> str:
    key = source_key(workspace_id, original_name)
    await storage.save(key, path)
    return key


def build_source_file(
    *,
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID | None,
    original_name: str,
    storage_key: str,
    identity: SourceIdentity,
    size_bytes: int,
    expires_at: datetime | None,
) -> MediaFile:
    return MediaFile(
        workspace_id=workspace_id,
        folder_id=folder_id,
        original_name=original_name,
        display_name=sanitize_filename(original_name),
        kind=MediaFileKind.SOURCE,
        storage_key=storage_key,
        media_type=identity.media_type,
        detected_format=identity.input_format.name,
        size_bytes=size_bytes,
        status=MediaFileStatus.READY,
        expires_at=expires_at,
    )


def build_output_file(
    *,
    workspace_id: uuid.UUID,
    folder_id: uuid.UUID | None,
    display_name: str,
    storage_key: str,
    media_type: MediaType,
    detected_format: str,
    size_bytes: int,
    expires_at: datetime | None,
) -> MediaFile:
    return MediaFile(
        workspace_id=workspace_id,
        folder_id=folder_id,
        original_name=display_name,
        display_name=display_name,
        kind=MediaFileKind.OUTPUT,
        storage_key=storage_key,
        media_type=media_type,
        detected_format=detected_format,
        size_bytes=size_bytes,
        status=MediaFileStatus.READY,
        expires_at=expires_at,
    )


async def output_files_for_source(db: AsyncSession, source: MediaFile) -> list[MediaFile]:
    result = await db.scalars(
        select(MediaFile)
        .join(ConversionOutput, ConversionOutput.media_file_id == MediaFile.id)
        .join(ConversionJob, ConversionJob.id == ConversionOutput.conversion_job_id)
        .where(ConversionJob.source_file_id == source.id)
    )
    return list(result)
