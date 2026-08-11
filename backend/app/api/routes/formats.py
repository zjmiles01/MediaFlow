from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.media.registry import INPUT_FORMATS, OUTPUT_FORMATS, targets_for
from app.schemas.formats import (
    ConversionLimits,
    FormatsResponse,
    InputFormatInfo,
    OutputFormatInfo,
    UploadCapabilities,
)

router = APIRouter(tags=["formats"])


@router.get("/formats", response_model=FormatsResponse)
async def list_formats(settings: Annotated[Settings, Depends(get_settings)]) -> FormatsResponse:
    return FormatsResponse(
        inputs=[
            InputFormatInfo(
                name=fmt.name,
                label=fmt.label,
                media_type=fmt.media_type,
                extensions=list(fmt.extensions),
                targets=list(targets_for(fmt.name)),
            )
            for fmt in INPUT_FORMATS.values()
        ],
        outputs=[
            OutputFormatInfo(
                name=fmt.name,
                label=fmt.label,
                media_type=fmt.media_type,
                extension=fmt.extension,
                content_type=fmt.content_type,
            )
            for fmt in OUTPUT_FORMATS.values()
        ],
        limits=ConversionLimits(
            max_upload_bytes=settings.max_upload_bytes,
            conversion_timeout_seconds=settings.conversion_timeout_seconds,
            quick_workspace_ttl_minutes=settings.quick_workspace_ttl_minutes,
        ),
        uploads=UploadCapabilities(
            direct_upload_enabled=settings.direct_upload_enabled,
            direct_upload_threshold_bytes=settings.upload_direct_threshold_bytes,
            direct_download_threshold_bytes=settings.download_direct_threshold_bytes,
            max_upload_bytes=settings.max_upload_bytes,
        ),
    )
