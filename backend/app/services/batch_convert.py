import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import ConversionConflictError, UnsupportedConversionPairError
from app.media.registry import resolve_conversion
from app.models import ConversionJob, ConversionStatus, MediaFileKind, Workspace
from app.models.mixins import utcnow
from app.services.temporary_workspace import get_file

ACTIVE_STATUSES = (ConversionStatus.PENDING, ConversionStatus.PROCESSING)


@dataclass(frozen=True, slots=True)
class ConversionRequest:
    file_id: uuid.UUID
    target_format: str


async def create_jobs(
    db: AsyncSession, workspace: Workspace, requests: list[ConversionRequest], settings: Settings
) -> list[ConversionJob]:
    jobs = []
    requested_pairs: set[tuple[uuid.UUID, str]] = set()
    for request in requests:
        source = await get_file(db, workspace, request.file_id)
        if source.kind is not MediaFileKind.SOURCE:
            raise UnsupportedConversionPairError("Converted outputs cannot be converted again.")
        target = resolve_conversion(source.detected_format, request.target_format).target
        pair = (source.id, target.name)
        if pair in requested_pairs:
            raise ConversionConflictError
        requested_pairs.add(pair)

        active = await db.scalar(
            select(ConversionJob.id).where(
                ConversionJob.source_file_id == source.id,
                ConversionJob.target_format == target.name,
                ConversionJob.status.in_(ACTIVE_STATUSES),
            )
        )
        if active is not None:
            raise ConversionConflictError(
                f"{source.display_name} is already converting to {target.label}."
            )

        jobs.append(
            ConversionJob(
                workspace_id=workspace.id,
                source_file_id=source.id,
                target_format=target.name,
                status=ConversionStatus.PENDING,
                max_attempts=settings.job_max_attempts,
                progress_stage="queued",
            )
        )

    db.add_all(jobs)
    workspace.updated_at = utcnow()
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ConversionConflictError from None
    return jobs
