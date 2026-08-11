import pytest

from app.core.errors import (
    UnsupportedConversionPairError,
    UnsupportedInputFormatError,
    UnsupportedOutputFormatError,
)
from app.media.catalog import (
    ArchiveOptions,
    DocumentOptions,
    Engine,
    FfmpegOptions,
    ImageOptions,
    OfficeOptions,
)
from app.media.registry import (
    CONVERSIONS,
    INPUT_FORMATS,
    OUTPUT_FORMATS,
    find_input_formats,
    get_input_format,
    get_output_format,
    match_extension,
    resolve_conversion,
    targets_for,
)
from app.models.enums import MediaType

CATEGORY_ENGINES = {
    MediaType.VIDEO: Engine.FFMPEG,
    MediaType.AUDIO: Engine.FFMPEG,
    MediaType.IMAGE: Engine.IMAGE,
    MediaType.SPREADSHEET: Engine.OFFICE,
    MediaType.PRESENTATION: Engine.OFFICE,
    MediaType.ARCHIVE: Engine.ARCHIVE,
}

OPTION_TYPES = {
    Engine.FFMPEG: FfmpegOptions,
    Engine.IMAGE: ImageOptions,
    Engine.OFFICE: OfficeOptions,
    Engine.DOCUMENT: DocumentOptions,
    Engine.ARCHIVE: ArchiveOptions,
}


@pytest.mark.parametrize(
    ("source", "target", "engine"),
    [
        ("mov", "mp4", Engine.FFMPEG),
        ("mp4", "mp3", Engine.FFMPEG),
        ("wav", "flac", Engine.FFMPEG),
        ("wmv", "webm", Engine.FFMPEG),
        ("aiff", "ac3", Engine.FFMPEG),
        ("png", "webp", Engine.IMAGE),
        ("heic", "jpg", Engine.IMAGE),
        ("jpg", "avif", Engine.IMAGE),
        ("docx", "pdf", Engine.OFFICE),
        ("docx", "odt", Engine.OFFICE),
        ("html", "docx", Engine.OFFICE),
        ("xlsx", "csv", Engine.OFFICE),
        ("xlsx", "pdf", Engine.OFFICE),
        ("pptx", "pdf", Engine.OFFICE),
        ("odp", "pptx", Engine.OFFICE),
        ("md", "html", Engine.DOCUMENT),
        ("docx", "md", Engine.DOCUMENT),
        ("zip", "targz", Engine.ARCHIVE),
        ("gz", "zip", Engine.ARCHIVE),
    ],
)
def test_supported_pairs_resolve_to_the_expected_engine(
    source: str, target: str, engine: Engine
) -> None:
    spec = resolve_conversion(source, target)

    assert spec.source.name == source
    assert spec.target.name == target
    assert spec.engine is engine
    assert isinstance(spec.options, OPTION_TYPES[engine])


@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("mp3", "mp4"),
        ("wav", "webm"),
        ("flac", "mov"),
        ("mp4", "mp4"),
        ("mp3", "mp3"),
        ("png", "png"),
        ("png", "mp4"),
        ("png", "pdf"),
        ("mp4", "png"),
        ("docx", "png"),
        ("docx", "xlsx"),
        ("xlsx", "docx"),
        ("pptx", "docx"),
        ("md", "pdf"),
        ("md", "docx"),
        ("doc", "md"),
        ("zip", "zip"),
        ("zip", "pdf"),
        ("csv", "csv"),
    ],
)
def test_unsupported_pairs_are_rejected(source: str, target: str) -> None:
    with pytest.raises(UnsupportedConversionPairError):
        resolve_conversion(source, target)


def test_unknown_input_format_is_rejected() -> None:
    with pytest.raises(UnsupportedInputFormatError):
        get_input_format("rmvb")


def test_unknown_output_format_is_rejected() -> None:
    with pytest.raises(UnsupportedOutputFormatError):
        get_output_format("exe")


def test_pdf_is_an_output_only_format() -> None:
    assert "pdf" in OUTPUT_FORMATS
    assert "pdf" not in INPUT_FORMATS


def test_gzip_is_an_input_only_format() -> None:
    # a .gz holds a single file, so it is only ever the source of a repack
    assert "gz" in INPUT_FORMATS
    with pytest.raises(UnsupportedOutputFormatError):
        resolve_conversion("zip", "gz")


def test_format_lookup_is_case_insensitive() -> None:
    assert get_input_format("MP4").name == "mp4"
    assert get_output_format("MP3").name == "mp3"


def test_no_conversion_targets_its_own_format() -> None:
    assert not [pair for pair in CONVERSIONS if pair[0] == pair[1]]
    for name in INPUT_FORMATS:
        assert name not in targets_for(name)


def test_every_input_has_at_least_one_target() -> None:
    for name in INPUT_FORMATS:
        assert targets_for(name)


def test_every_target_exists_as_an_output_format() -> None:
    for name in INPUT_FORMATS:
        for target in targets_for(name):
            assert target in OUTPUT_FORMATS


def test_audio_inputs_never_target_video() -> None:
    video = {name for name, fmt in OUTPUT_FORMATS.items() if fmt.media_type is MediaType.VIDEO}
    for name, fmt in INPUT_FORMATS.items():
        if fmt.media_type is MediaType.AUDIO:
            assert not video.intersection(targets_for(name))


def test_video_inputs_target_only_video_and_audio() -> None:
    for name, fmt in INPUT_FORMATS.items():
        if fmt.media_type is MediaType.VIDEO:
            kinds = {OUTPUT_FORMATS[target].media_type for target in targets_for(name)}
            assert kinds == {MediaType.VIDEO, MediaType.AUDIO}


@pytest.mark.parametrize("category", [MediaType.IMAGE, MediaType.ARCHIVE, MediaType.PRESENTATION])
def test_categories_stay_inside_themselves(category: MediaType) -> None:
    # presentations may also export PDF, which the registry files under documents
    allowed = {category, MediaType.DOCUMENT} if category is MediaType.PRESENTATION else {category}
    for name, fmt in INPUT_FORMATS.items():
        if fmt.media_type is category:
            assert {OUTPUT_FORMATS[t].media_type for t in targets_for(name)} <= allowed


def test_each_pair_uses_the_engine_for_its_category() -> None:
    for spec in CONVERSIONS.values():
        expected = CATEGORY_ENGINES.get(spec.source.media_type)
        if expected is None:  # documents are split between LibreOffice and Pandoc
            assert spec.engine in (Engine.OFFICE, Engine.DOCUMENT)
            continue
        assert spec.engine is expected


def test_markdown_only_uses_pandoc() -> None:
    for spec in CONVERSIONS.values():
        if "md" in (spec.source.name, spec.target.name):
            assert spec.engine is Engine.DOCUMENT


def test_output_formats_are_completely_described() -> None:
    for fmt in OUTPUT_FORMATS.values():
        assert fmt.label
        assert fmt.extension and not fmt.extension.startswith(".")
        assert fmt.content_type.count("/") == 1


def test_ffmpeg_options_carry_a_muxer_and_arguments() -> None:
    for spec in CONVERSIONS.values():
        if spec.engine is Engine.FFMPEG:
            assert isinstance(spec.options, FfmpegOptions)
            assert spec.options.muxer
            assert spec.options.args


def test_office_filters_name_the_target_extension() -> None:
    for spec in CONVERSIONS.values():
        if spec.engine is Engine.OFFICE:
            assert isinstance(spec.options, OfficeOptions)
            extension, _, filter_name = spec.options.filter_name.partition(":")
            assert extension == spec.target.extension
            assert filter_name


def test_input_extensions_are_unique_and_dotted() -> None:
    seen: set[str] = set()
    for fmt in INPUT_FORMATS.values():
        for extension in fmt.extensions:
            assert extension.startswith(".")
            assert extension not in seen
            seen.add(extension)


def test_match_extension_prefers_the_longest_match() -> None:
    assert match_extension("backup.tar.gz") == ".tar.gz"
    assert match_extension("backup.gz") == ".gz"
    assert match_extension("holiday.JPEG") == ".jpeg"
    assert match_extension("notes") is None
    assert match_extension("notes.xyz") is None


def test_find_input_formats_filters_by_media_type() -> None:
    audio = find_input_formats(probe_names={"mov", "mp4"}, media_type=MediaType.AUDIO)
    video = find_input_formats(probe_names={"mov", "mp4"}, media_type=MediaType.VIDEO)

    assert [fmt.name for fmt in audio] == ["m4a"]
    assert sorted(fmt.name for fmt in video) == ["m4v", "mov", "mp4"]


def test_find_input_formats_separates_wmv_from_wma() -> None:
    video = find_input_formats(probe_names={"asf"}, media_type=MediaType.VIDEO)
    audio = find_input_formats(probe_names={"asf"}, media_type=MediaType.AUDIO)

    assert [fmt.name for fmt in video] == ["wmv"]
    assert [fmt.name for fmt in audio] == ["wma"]


def test_find_input_formats_returns_nothing_for_unknown_containers() -> None:
    assert find_input_formats(probe_names={"rm"}, media_type=MediaType.VIDEO) == []


def test_non_media_formats_are_never_probed_by_container_name() -> None:
    for fmt in INPUT_FORMATS.values():
        if fmt.media_type not in (MediaType.VIDEO, MediaType.AUDIO):
            assert fmt.probe_names == ()
