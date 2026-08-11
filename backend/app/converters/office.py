from pathlib import Path

from app.converters.base import (
    ConversionContext,
    require_output,
    run_tool,
    source_with_extension,
)
from app.core.config import Settings
from app.core.errors import ConversionFailedError
from app.media.registry import OfficeOptions

PROFILE_DIR = "libreoffice-profile"
OUTPUT_DIR = "libreoffice-output"


def build_args(
    settings: Settings, source: Path, outdir: Path, profile: Path, options: OfficeOptions
) -> list[str]:
    return [
        settings.libreoffice_path,
        "--headless",
        "--invisible",
        "--norestore",
        "--nolockcheck",
        "--nodefault",
        "--nofirststartwizard",
        f"-env:UserInstallation={profile.as_uri()}",
        "--convert-to",
        options.filter_name,
        "--outdir",
        str(outdir),
        str(source),
    ]


async def convert(context: ConversionContext) -> None:
    options = context.spec.options
    assert isinstance(options, OfficeOptions)
    outdir = context.workdir / OUTPUT_DIR
    profile = context.workdir / PROFILE_DIR
    outdir.mkdir(parents=True, exist_ok=True)

    await run_tool(
        build_args(context.settings, source_with_extension(context), outdir, profile, options),
        context,
        cwd=context.workdir,
        # LibreOffice writes caches and lock files under HOME; keep them inside the scratch job
        env={"HOME": str(context.workdir), "TMPDIR": str(context.workdir)},
    )

    # LibreOffice names the result after the source, and reports success even when it wrote nothing
    produced = sorted(outdir.glob(f"*.{context.spec.target.extension}"))
    if len(produced) != 1:
        raise ConversionFailedError(
            f"The file could not be converted to {context.spec.target.label}.",
            detail=f"libreoffice produced {len(produced)} output files",
        )
    require_output(context, produced[0])
