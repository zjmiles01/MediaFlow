from dataclasses import dataclass

from app.core.errors import (
    UnsupportedConversionPairError,
    UnsupportedInputFormatError,
    UnsupportedOutputFormatError,
)
from app.media.catalog import (
    ARCHIVE_INPUTS,
    ARCHIVE_OUTPUTS,
    AUDIO_INPUTS,
    AUDIO_OUTPUTS,
    CALC_FILTERS,
    DOCUMENT_INPUTS,
    DOCUMENT_OUTPUTS,
    IMAGE_INPUTS,
    IMAGE_OUTPUTS,
    IMPRESS_FILTERS,
    PANDOC_PAIRS,
    PRESENTATION_INPUTS,
    PRESENTATION_OUTPUTS,
    SPREADSHEET_INPUTS,
    SPREADSHEET_OUTPUTS,
    VIDEO_INPUTS,
    VIDEO_OUTPUTS,
    WRITER_FILTERS,
    ArchiveOptions,
    ConverterOptions,
    DocumentOptions,
    Engine,
    FfmpegOptions,
    ImageOptions,
    InputFormat,
    OfficeOptions,
    OutputFormat,
)
from app.models.enums import MediaType

# LibreOffice Writer opens these; Markdown is handled by Pandoc instead
WRITER_SOURCES = ("docx", "doc", "odt", "rtf", "txt", "html")


@dataclass(frozen=True, slots=True)
class ConversionSpec:
    source: InputFormat
    target: OutputFormat
    engine: Engine
    options: ConverterOptions


def _collect(*groups: tuple[InputFormat, ...]) -> dict[str, InputFormat]:
    return {fmt.name: fmt for group in groups for fmt in group}


INPUT_FORMATS: dict[str, InputFormat] = _collect(
    VIDEO_INPUTS,
    AUDIO_INPUTS,
    IMAGE_INPUTS,
    DOCUMENT_INPUTS,
    SPREADSHEET_INPUTS,
    PRESENTATION_INPUTS,
    ARCHIVE_INPUTS,
)

OUTPUT_FORMATS: dict[str, OutputFormat] = {
    **{name: entry[0] for name, entry in VIDEO_OUTPUTS.items()},
    **{name: entry[0] for name, entry in AUDIO_OUTPUTS.items()},
    **{name: entry[0] for name, entry in IMAGE_OUTPUTS.items()},
    **DOCUMENT_OUTPUTS,
    **SPREADSHEET_OUTPUTS,
    **PRESENTATION_OUTPUTS,
    **{name: entry[0] for name, entry in ARCHIVE_OUTPUTS.items()},
}


def _build_conversions() -> dict[tuple[str, str], ConversionSpec]:
    specs: dict[tuple[str, str], ConversionSpec] = {}

    def add(source: InputFormat, target: OutputFormat, engine: Engine, options: ConverterOptions):
        if source.name != target.name:
            specs[(source.name, target.name)] = ConversionSpec(source, target, engine, options)

    for source in VIDEO_INPUTS:
        for target, options in (*VIDEO_OUTPUTS.values(), *AUDIO_OUTPUTS.values()):
            add(source, target, Engine.FFMPEG, options)

    for source in AUDIO_INPUTS:
        for target, options in AUDIO_OUTPUTS.values():
            add(source, target, Engine.FFMPEG, options)

    for source in IMAGE_INPUTS:
        for target, options in IMAGE_OUTPUTS.values():
            add(source, target, Engine.IMAGE, options)

    for source in DOCUMENT_INPUTS:
        for name, target in DOCUMENT_OUTPUTS.items():
            pandoc = PANDOC_PAIRS.get((source.name, name))
            if pandoc is not None:
                add(source, target, Engine.DOCUMENT, pandoc)
            elif source.name in WRITER_SOURCES and name in WRITER_FILTERS:
                add(source, target, Engine.OFFICE, OfficeOptions(WRITER_FILTERS[name]))

    for sources, outputs, filters in (
        (SPREADSHEET_INPUTS, SPREADSHEET_OUTPUTS, CALC_FILTERS),
        (PRESENTATION_INPUTS, PRESENTATION_OUTPUTS, IMPRESS_FILTERS),
    ):
        for source in sources:
            for name in filters:
                target = outputs.get(name) or DOCUMENT_OUTPUTS[name]
                add(source, target, Engine.OFFICE, OfficeOptions(filters[name]))

    for source in ARCHIVE_INPUTS:
        for target, options in ARCHIVE_OUTPUTS.values():
            add(source, target, Engine.ARCHIVE, options)

    return specs


CONVERSIONS: dict[tuple[str, str], ConversionSpec] = _build_conversions()

TARGETS: dict[str, tuple[str, ...]] = {
    name: tuple(target for source, target in CONVERSIONS if source == name)
    for name in INPUT_FORMATS
}

INPUT_EXTENSIONS: tuple[str, ...] = tuple(
    sorted(
        {extension for fmt in INPUT_FORMATS.values() for extension in fmt.extensions},
        key=len,
        reverse=True,
    )
)


def targets_for(name: str) -> tuple[str, ...]:
    return TARGETS.get(name, ())


def get_input_format(name: str) -> InputFormat:
    try:
        return INPUT_FORMATS[name.lower()]
    except KeyError:
        raise UnsupportedInputFormatError(f"Input format {name!r} is not supported.") from None


def get_output_format(name: str) -> OutputFormat:
    try:
        return OUTPUT_FORMATS[name.lower()]
    except KeyError:
        raise UnsupportedOutputFormatError(f"Output format {name!r} is not supported.") from None


def resolve_conversion(input_name: str, output_name: str) -> ConversionSpec:
    source = get_input_format(input_name)
    target = get_output_format(output_name)
    spec = CONVERSIONS.get((source.name, target.name))
    if spec is None:
        raise UnsupportedConversionPairError(
            f"Converting {source.label} to {target.label} is not supported."
        )
    return spec


def find_input_formats(*, probe_names: set[str], media_type: MediaType) -> list[InputFormat]:
    return [
        fmt
        for fmt in INPUT_FORMATS.values()
        if fmt.media_type is media_type and probe_names.intersection(fmt.probe_names)
    ]


def match_extension(filename: str) -> str | None:
    lowered = filename.lower()
    return next((extension for extension in INPUT_EXTENSIONS if lowered.endswith(extension)), None)


__all__ = [
    "CONVERSIONS",
    "INPUT_EXTENSIONS",
    "INPUT_FORMATS",
    "OUTPUT_FORMATS",
    "ArchiveOptions",
    "ConversionSpec",
    "DocumentOptions",
    "Engine",
    "FfmpegOptions",
    "ImageOptions",
    "InputFormat",
    "OfficeOptions",
    "OutputFormat",
    "find_input_formats",
    "get_input_format",
    "get_output_format",
    "match_extension",
    "resolve_conversion",
    "targets_for",
]
