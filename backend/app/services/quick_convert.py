import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.core.errors import ConversionExpiredError, JobNotFoundError
from app.media.identify import identify_source
from app.media.registry import get_output_format, resolve_conversion
from app.models import (
    ConversionJob,
    ConversionOutput,
    ConversionStatus,
    Workspace,
    WorkspaceType,
)
from app.models.mixins import as_utc
from app.services.media_files import build_source_file, store_source_object
from app.services.uploads import StagedUpload
from app.storage import Storage

QUICK_WORKSPACE_NAME = "Quick Convert"


async def create_quick_conversion(
    session: AsyncSession,
    storage: Storage,
    settings: Settings,
    upload: StagedUpload,
    target_format_name: str,
) -> ConversionJob:
    requested = get_output_format(target_format_name)
    identity = await identify_source(settings, upload.path, original_name=upload.original_name)
    target = resolve_conversion(identity.input_format.name, requested.name).target

    workspace = Workspace(
        name=QUICK_WORKSPACE_NAME,
        workspace_type=WorkspaceType.QUICK,
        expires_at=datetime.now(UTC) + timedelta(minutes=settings.quick_workspace_ttl_minutes),
    )
    session.add(workspace)
    await session.flush()

    storage_key = await store_source_object(
        storage,
        workspace_id=workspace.id,
        path=upload.path,
        original_name=upload.original_name,
    )
    source_file = build_source_file(
        workspace_id=workspace.id,
        folder_id=None,
        original_name=upload.original_name,
        storage_key=storage_key,
        identity=identity,
        size_bytes=upload.size_bytes,
        expires_at=workspace.expires_at,
    )
    session.add(source_file)
    await session.flush()

    job = ConversionJob(
        workspace_id=workspace.id,
        source_file_id=source_file.id,
        target_format=target.name,
        status=ConversionStatus.PENDING,
        max_attempts=settings.job_max_attempts,
        progress_stage="queued",
    )
    session.add(job)
    await session.commit()
    return job


async def load_job(session: AsyncSession, job_id: uuid.UUID) -> ConversionJob:
    result = await session.execute(
        select(ConversionJob)
        .where(ConversionJob.id == job_id)
        .options(
            selectinload(ConversionJob.workspace),
            selectinload(ConversionJob.source_file),
            selectinload(ConversionJob.outputs).selectinload(ConversionOutput.media_file),
        )
    )
    job = result.scalar_one_or_none()
    if job is None:
        raise JobNotFoundError
    expires_at = job.workspace.expires_at
    if expires_at is not None and as_utc(expires_at) <= datetime.now(UTC):
        raise ConversionExpiredError
    return job
