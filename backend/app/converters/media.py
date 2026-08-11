from app.converters.base import ConversionContext, require_output
from app.media.ffmpeg import convert_media_with_progress
from app.media.registry import FfmpegOptions


async def convert(context: ConversionContext) -> None:
    options = context.spec.options
    assert isinstance(options, FfmpegOptions)
    await convert_media_with_progress(
        context.settings,
        context.source,
        context.target,
        options,
        label=context.spec.target.label,
        duration_seconds=context.duration_seconds,
        on_progress=context.on_progress,
        is_cancel_requested=context.is_cancel_requested,
    )
    require_output(context)
