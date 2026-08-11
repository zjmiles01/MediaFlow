from pathlib import Path

from app.converters.base import ConversionContext, require_output, run_tool
from app.core.config import Settings
from app.core.errors import ConversionFailedError
from app.media.identify import sniff
from app.media.registry import ImageOptions


def build_args(settings: Settings, source: Path, target: Path, options: ImageOptions) -> list[str]:
    # [0] reads only the first frame, so an animated source still yields exactly one output file
    return [settings.imagemagick_path, f"{source}[0]", *options.args, str(target)]


async def convert(context: ConversionContext) -> None:
    options = context.spec.options
    assert isinstance(options, ImageOptions)
    await run_tool(
        build_args(context.settings, context.source, context.target, options),
        context,
        cwd=context.workdir,
    )
    require_output(context)
    # ImageMagick only warns when an encoder is missing, so confirm what actually came out
    produced = sniff(context.target, context.target.name)
    if produced != context.spec.target.name:
        raise ConversionFailedError(
            f"The file could not be converted to {context.spec.target.label}.",
            detail=f"expected {context.spec.target.name}, produced {produced}",
        )
