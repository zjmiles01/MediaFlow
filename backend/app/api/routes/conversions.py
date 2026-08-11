import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, Request, UploadFile, status

from app.api.deps import ScratchDep, SessionDep, SettingsDep, StorageDep
from app.api.downloads import DownloadResponse, build_download_response
from app.core.config import Settings
from app.core.errors import ConversionExpiredError, OutputNotReadyError
from app.media.registry import get_output_format
from app.models import ConversionJob, ConversionStatus
from app.schemas.conversion import ConversionOutputInfo, ConversionResponse, ConversionSource
from app.services.job_queue import request_cancellation
from app.services.quick_convert import create_quick_conversion, load_job
from app.services.uploads import enforce_content_length, staged_upload

router = APIRouter(prefix="/conversions", tags=["conversions"])


def build_response(job: ConversionJob, settings: Settings) -> ConversionResponse:
    output = job.outputs[0].media_file if job.outputs else None
    ready = job.status is ConversionStatus.COMPLETED and output is not None
    return ConversionResponse(
        id=job.id,
        status=job.status,
        target_format=job.target_format,
        source=ConversionSource(
            filename=job.source_file.original_name,
            format=job.source_file.detected_format,
            media_type=job.source_file.media_type,
            size_bytes=job.source_file.size_bytes,
        ),
        output=ConversionOutputInfo(
            filename=output.original_name,
            format=output.detected_format,
            media_type=output.media_type,
            size_bytes=output.size_bytes,
        )
        if output
        else None,
        download_url=f"{settings.api_v1_prefix}/conversions/{job.id}/download" if ready else None,
        error_message=job.error_message,
        progress_percent=job.progress_percent,
        progress_stage=job.progress_stage,
        attempt_count=job.attempt_count,
        queued_at=job.queued_at,
        can_cancel=job.status in (ConversionStatus.PENDING, ConversionStatus.PROCESSING),
        expires_at=job.workspace.expires_at,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
    )


@router.post("", response_model=ConversionResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_conversion(
    request: Request,
    session: SessionDep,
    storage: StorageDep,
    scratch: ScratchDep,
    settings: SettingsDep,
    file: Annotated[UploadFile, File()],
    target_format: Annotated[str, Form()],
) -> ConversionResponse:
    enforce_content_length(request, settings.max_upload_bytes)
    async with staged_upload(
        file.read,
        file.filename or "upload",
        max_bytes=settings.max_upload_bytes,
        scratch=scratch,
    ) as upload:
        job = await create_quick_conversion(session, storage, settings, upload, target_format)

    return build_response(await load_job(session, job.id), settings)


@router.get("/{job_id}", response_model=ConversionResponse)
async def get_conversion(
    job_id: uuid.UUID, session: SessionDep, settings: SettingsDep
) -> ConversionResponse:
    return build_response(await load_job(session, job_id), settings)


@router.post("/{job_id}/cancel", response_model=ConversionResponse)
async def cancel_conversion(
    job_id: uuid.UUID, session: SessionDep, settings: SettingsDep
) -> ConversionResponse:
    job = await load_job(session, job_id)
    await request_cancellation(session, job)
    return build_response(await load_job(session, job_id), settings)


@router.get("/{job_id}/download", response_model=None)
async def download_conversion(
    job_id: uuid.UUID, session: SessionDep, storage: StorageDep, settings: SettingsDep
) -> DownloadResponse:
    job = await load_job(session, job_id)
    if job.status is not ConversionStatus.COMPLETED or not job.outputs:
        raise OutputNotReadyError

    output = job.outputs[0].media_file
    return await build_download_response(
        storage,
        settings,
        key=output.storage_key,
        filename=output.original_name,
        content_type=get_output_format(output.detected_format).content_type,
        missing_error=ConversionExpiredError,
    )
