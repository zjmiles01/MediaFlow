from pathlib import Path

from app.converters.base import (
    ConversionContext,
    require_output,
    run_tool,
    source_with_extension,
)
from app.core.config import Settings
from app.media.registry import DocumentOptions


def build_args(
    settings: Settings, source: Path, target: Path, options: DocumentOptions
) -> list[str]:
    return [
        settings.pandoc_path,
        # --sandbox stops a crafted document from pulling in files outside the conversion
        "--sandbox",
        "-f",
        options.reader,
        "-t",
        options.writer,
        *options.args,
        "-o",
        str(target),
        str(source),
    ]


async def convert(context: ConversionContext) -> None:
    options = context.spec.options
    assert isinstance(options, DocumentOptions)
    await run_tool(
        build_args(context.settings, source_with_extension(context), context.target, options),
        context,
        cwd=context.workdir,
        env={"HOME": str(context.workdir)},
    )
    require_output(context)
