import tarfile
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

from app.converters import get_converter
from app.converters.archives import Limits as ArchiveLimits
from app.converters.archives import (
    build_seven_zip_add_args,
    build_seven_zip_extract_args,
    check_entry_path,
    check_seven_zip_listing,
    check_totals,
)
from app.converters.base import ConversionContext, run_tool
from app.converters.documents import build_args as build_pandoc_args
from app.converters.images import build_args as build_magick_args
from app.converters.office import build_args as build_office_args
from app.core.config import Settings
from app.core.errors import (
    ArchiveTooLargeError,
    ConversionFailedError,
    ConversionTimeoutError,
    UnsafeArchiveError,
)
from app.media.ffmpeg import ConversionCancelledError
from app.media.identify import sniff
from app.media.registry import ImageOptions, OfficeOptions, resolve_conversion
from tests.conftest import (
    requires_ffmpeg,
    requires_imagemagick,
    requires_libreoffice,
    requires_pandoc,
    requires_sevenzip,
)
from tests.fixtures import (
    CSV,
    HTML,
    MARKDOWN,
    PLAIN_TEXT,
    gzip_bytes,
    png_bytes,
    tar_bytes,
    tar_with_member,
    zip_bytes,
)


def make_context(
    tmp_path: Path,
    source: Path,
    pair: tuple[str, str],
    *,
    cancel: Callable[[], bool] = lambda: False,
    settings: Settings | None = None,
) -> ConversionContext:
    spec = resolve_conversion(*pair)
    work = tmp_path / "work"
    work.mkdir(parents=True, exist_ok=True)

    async def is_cancel_requested() -> bool:
        return cancel()

    async def on_progress(_: float | None) -> None:
        return None

    return ConversionContext(
        settings=settings or Settings(),
        spec=spec,
        source=source,
        target=work / f"output.{spec.target.extension}",
        workdir=work,
        duration_seconds=None,
        on_progress=on_progress,
        is_cancel_requested=is_cancel_requested,
    )


async def convert(context: ConversionContext) -> Path:
    await get_converter(context.spec.engine)(context)
    return context.target


def source_file(tmp_path: Path, name: str, payload: bytes | str) -> Path:
    path = tmp_path / name
    path.write_bytes(payload.encode() if isinstance(payload, str) else payload)
    return path


# --- argument construction -------------------------------------------------


def test_image_args_are_a_plain_argument_array(tmp_path: Path) -> None:
    args = build_magick_args(
        Settings(), tmp_path / "in put.png", tmp_path / "out.jpg", ImageOptions(("-strip",))
    )

    assert args[0] == "magick"
    assert args[1] == f"{tmp_path / 'in put.png'}[0]"
    assert args[-1] == str(tmp_path / "out.jpg")
    assert all(isinstance(arg, str) for arg in args)
    assert not any(";" in arg or "&&" in arg or "|" in arg for arg in args)


def test_office_args_isolate_the_profile_and_output_directory(tmp_path: Path) -> None:
    args = build_office_args(
        Settings(),
        tmp_path / "a.docx",
        tmp_path / "out",
        tmp_path / "profile",
        OfficeOptions("pdf:writer_pdf_Export"),
    )

    assert args[0] == "soffice"
    assert "--headless" in args
    assert f"-env:UserInstallation={(tmp_path / 'profile').as_uri()}" in args
    assert args[args.index("--convert-to") + 1] == "pdf:writer_pdf_Export"
    assert args[args.index("--outdir") + 1] == str(tmp_path / "out")
    assert args[-1] == str(tmp_path / "a.docx")


def test_pandoc_args_always_sandbox(tmp_path: Path) -> None:
    options = resolve_conversion("md", "html").options
    args = build_pandoc_args(Settings(), tmp_path / "a.md", tmp_path / "b.html", options)

    assert args[0] == "pandoc"
    assert "--sandbox" in args
    assert args[args.index("-f") + 1] == "markdown"
    assert args[args.index("-t") + 1] == "html5"
    assert args[args.index("-o") + 1] == str(tmp_path / "b.html")


def test_seven_zip_args_stop_option_parsing_before_the_paths(tmp_path: Path) -> None:
    extract = build_seven_zip_extract_args(Settings(), tmp_path / "-weird.7z", tmp_path / "out")
    add = build_seven_zip_add_args(Settings(), tmp_path / "out.7z")

    assert extract[-2:] == ["--", str(tmp_path / "-weird.7z")]
    assert f"-o{tmp_path / 'out'}" in extract
    assert add[-2:] == [str(tmp_path / "out.7z"), "."]


# --- process supervision ---------------------------------------------------


async def test_run_tool_reports_a_failing_process(tmp_path: Path) -> None:
    context = make_context(tmp_path, tmp_path / "a.png", ("png", "jpg"))

    with pytest.raises(ConversionFailedError):
        await run_tool(["sh", "-c", "echo boom >&2; exit 2"], context)


async def test_run_tool_enforces_the_conversion_timeout(tmp_path: Path) -> None:
    settings = Settings(conversion_timeout_seconds=0.3, ffmpeg_cancel_grace_seconds=0.2)
    context = make_context(tmp_path, tmp_path / "a.png", ("png", "jpg"), settings=settings)
    started = time.monotonic()

    with pytest.raises(ConversionTimeoutError):
        await run_tool(["sleep", "10"], context)

    assert time.monotonic() - started < 5


async def test_run_tool_stops_a_cancelled_process(tmp_path: Path) -> None:
    context = make_context(tmp_path, tmp_path / "a.png", ("png", "jpg"), cancel=lambda: True)

    with pytest.raises(ConversionCancelledError):
        await run_tool(["sleep", "10"], context)


async def test_run_tool_returns_stdout_for_inspection(tmp_path: Path) -> None:
    context = make_context(tmp_path, tmp_path / "a.png", ("png", "jpg"))

    assert (await run_tool(["sh", "-c", "echo listing; echo noise >&2"], context)) == "listing\n"


async def test_run_tool_reports_a_missing_executable(tmp_path: Path) -> None:
    context = make_context(tmp_path, tmp_path / "a.png", ("png", "jpg"))

    with pytest.raises(ConversionFailedError) as error:
        await run_tool(["mediaflow-does-not-exist"], context)

    assert "executable not found" in (error.value.detail or "")


# --- images ----------------------------------------------------------------


@requires_imagemagick
@pytest.mark.parametrize("target", ["jpg", "webp", "gif", "bmp", "tiff", "ico", "avif", "heic"])
async def test_png_converts_to_every_registered_image_target(tmp_path: Path, target: str) -> None:
    context = make_context(tmp_path, source_file(tmp_path, "a.png", png_bytes()), ("png", target))

    output = await convert(context)

    assert output.stat().st_size > 0
    assert sniff(output, output.name) == target


@requires_imagemagick
async def test_a_converted_image_round_trips_back_to_png(tmp_path: Path) -> None:
    webp = await convert(
        make_context(tmp_path, source_file(tmp_path, "a.png", png_bytes()), ("png", "webp"))
    )
    back = await convert(make_context(tmp_path / "second", webp, ("webp", "png")))

    assert sniff(back, back.name) == "png"


@requires_imagemagick
async def test_a_corrupt_image_fails_without_leaving_an_output(tmp_path: Path) -> None:
    context = make_context(
        tmp_path, source_file(tmp_path, "a.png", b"\x89PNG\r\n\x1a\nbroken"), ("png", "jpg")
    )

    with pytest.raises(ConversionFailedError):
        await convert(context)

    assert not context.target.is_file() or context.target.stat().st_size == 0


# --- documents, spreadsheets and presentations -----------------------------


@requires_libreoffice
@pytest.mark.parametrize("target", ["pdf", "docx", "odt", "rtf", "html"])
async def test_text_converts_through_libreoffice(tmp_path: Path, target: str) -> None:
    context = make_context(tmp_path, source_file(tmp_path, "a.txt", PLAIN_TEXT), ("txt", target))

    output = await convert(context)

    assert output.stat().st_size > 0


@requires_libreoffice
async def test_a_generated_docx_converts_to_pdf_and_odt(tmp_path: Path) -> None:
    docx = await convert(
        make_context(tmp_path, source_file(tmp_path, "a.txt", PLAIN_TEXT), ("txt", "docx"))
    )

    pdf = await convert(make_context(tmp_path / "pdf", docx, ("docx", "pdf")))
    odt = await convert(make_context(tmp_path / "odt", docx, ("docx", "odt")))

    assert pdf.read_bytes().startswith(b"%PDF-")
    assert sniff(odt, odt.name) == "odt"


@requires_libreoffice
async def test_libreoffice_keeps_its_profile_inside_the_job_directory(tmp_path: Path) -> None:
    context = make_context(tmp_path, source_file(tmp_path, "a.txt", PLAIN_TEXT), ("txt", "pdf"))

    await convert(context)

    assert (context.workdir / "libreoffice-profile").is_dir()
    assert (context.workdir / "libreoffice-output").is_dir()


@requires_libreoffice
@pytest.mark.parametrize("target", ["xlsx", "ods", "pdf"])
async def test_csv_converts_through_calc(tmp_path: Path, target: str) -> None:
    output = await convert(
        make_context(tmp_path, source_file(tmp_path, "a.csv", CSV), ("csv", target))
    )

    assert output.stat().st_size > 0


@requires_libreoffice
async def test_a_generated_spreadsheet_converts_back_to_csv(tmp_path: Path) -> None:
    xlsx = await convert(
        make_context(tmp_path, source_file(tmp_path, "a.csv", CSV), ("csv", "xlsx"))
    )

    csv = await convert(make_context(tmp_path / "csv", xlsx, ("xlsx", "csv")))

    assert "widget" in csv.read_text()


@requires_libreoffice
@requires_pandoc
async def test_a_generated_presentation_converts_to_pdf_and_odp(tmp_path: Path) -> None:
    pptx = tmp_path / "deck.pptx"
    context = make_context(tmp_path, source_file(tmp_path, "a.md", MARKDOWN), ("md", "html"))
    await run_tool(
        ["pandoc", "-t", "pptx", "-o", str(pptx), str(context.source)],
        context,
    )

    pdf = await convert(make_context(tmp_path / "pdf", pptx, ("pptx", "pdf")))
    odp = await convert(make_context(tmp_path / "odp", pptx, ("pptx", "odp")))

    assert pdf.read_bytes().startswith(b"%PDF-")
    assert sniff(odp, odp.name) == "odp"


@requires_libreoffice
async def test_a_document_that_libreoffice_cannot_read_fails(tmp_path: Path) -> None:
    context = make_context(
        tmp_path,
        source_file(tmp_path, "a.docx", zip_bytes({"word/document.xml": b"<broken"})),
        ("docx", "pdf"),
    )

    with pytest.raises(ConversionFailedError):
        await convert(context)


@requires_pandoc
@pytest.mark.parametrize("target", ["html", "txt", "rtf"])
async def test_markdown_converts_through_pandoc(tmp_path: Path, target: str) -> None:
    output = await convert(
        make_context(tmp_path, source_file(tmp_path, "a.md", MARKDOWN), ("md", target))
    )

    assert "MediaFlow" in output.read_text()


@requires_pandoc
async def test_html_converts_back_to_markdown(tmp_path: Path) -> None:
    output = await convert(
        make_context(tmp_path, source_file(tmp_path, "a.html", HTML), ("html", "md"))
    )

    assert output.read_text().startswith("# Heading")


# --- archives --------------------------------------------------------------


TREE = {"notes.txt": b"one", "nested/deep.txt": b"two"}


def read_zip(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def read_tar(path: Path, *, compressed: bool = False) -> dict[str, bytes]:
    with tarfile.open(path, "r:gz" if compressed else "r:") as archive:
        return {
            member.name: archive.extractfile(member).read()
            for member in archive.getmembers()
            if member.isreg()
        }


async def test_zip_repacks_into_tar(tmp_path: Path) -> None:
    output = await convert(
        make_context(tmp_path, source_file(tmp_path, "a.zip", zip_bytes(TREE)), ("zip", "tar"))
    )

    assert read_tar(output) == TREE


async def test_tar_repacks_into_zip(tmp_path: Path) -> None:
    output = await convert(
        make_context(tmp_path, source_file(tmp_path, "a.tar", tar_bytes(TREE)), ("tar", "zip"))
    )

    assert read_zip(output) == TREE


async def test_compressed_tar_repacks_into_zip(tmp_path: Path) -> None:
    source = source_file(tmp_path, "a.tar.gz", tar_bytes(TREE, compressed=True))

    output = await convert(make_context(tmp_path, source, ("targz", "zip")))

    assert read_zip(output) == TREE


async def test_zip_repacks_into_compressed_tar(tmp_path: Path) -> None:
    output = await convert(
        make_context(tmp_path, source_file(tmp_path, "a.zip", zip_bytes(TREE)), ("zip", "targz"))
    )

    assert read_tar(output, compressed=True) == TREE


async def test_gzip_repacks_its_single_member_into_zip(tmp_path: Path) -> None:
    source = source_file(tmp_path, "a.gz", gzip_bytes(b"payload", filename="notes.txt"))

    output = await convert(make_context(tmp_path, source, ("gz", "zip")))

    assert read_zip(output) == {"notes.txt": b"payload"}


@pytest.mark.parametrize(
    "name", ["../escape.txt", "/etc/passwd", "nested/../../escape.txt", "C:\\windows\\evil"]
)
def test_entry_paths_that_escape_are_rejected(name: str) -> None:
    with pytest.raises(UnsafeArchiveError):
        check_entry_path(name)


@pytest.mark.parametrize("name", ["a.txt", "nested/deep.txt", "a b/c-d_e.txt"])
def test_ordinary_entry_paths_are_accepted(name: str) -> None:
    assert check_entry_path(name) == name


async def test_a_zip_with_a_traversal_entry_is_rejected(tmp_path: Path) -> None:
    source = source_file(tmp_path, "a.zip", zip_bytes({"../escape.txt": b"x"}))
    context = make_context(tmp_path, source, ("zip", "tar"))

    with pytest.raises(UnsafeArchiveError):
        await convert(context)

    assert not context.target.exists()
    assert not (tmp_path / "escape.txt").exists()


async def test_a_tar_with_a_symlink_is_rejected(tmp_path: Path) -> None:
    info = tarfile.TarInfo("link")
    info.type = tarfile.SYMTYPE
    info.linkname = "/etc/passwd"
    source = source_file(tmp_path, "a.tar", tar_with_member(info))
    context = make_context(tmp_path, source, ("tar", "zip"))

    with pytest.raises(UnsafeArchiveError):
        await convert(context)


async def test_an_empty_archive_is_rejected(tmp_path: Path) -> None:
    context = make_context(tmp_path, source_file(tmp_path, "a.zip", zip_bytes({})), ("zip", "tar"))

    with pytest.raises(UnsafeArchiveError):
        await convert(context)


async def test_an_archive_with_too_many_entries_is_rejected(tmp_path: Path) -> None:
    settings = Settings(archive_max_entries=2)
    source = source_file(tmp_path, "a.zip", zip_bytes({f"f{n}.txt": b"x" for n in range(5)}))

    with pytest.raises(ArchiveTooLargeError):
        await convert(make_context(tmp_path, source, ("zip", "tar"), settings=settings))


async def test_an_archive_that_expands_too_far_is_rejected(tmp_path: Path) -> None:
    settings = Settings(archive_max_extracted_bytes=64)
    source = source_file(tmp_path, "a.zip", zip_bytes({"big.txt": b"x" * 4096}))

    with pytest.raises(ArchiveTooLargeError):
        await convert(make_context(tmp_path, source, ("zip", "tar"), settings=settings))


def test_totals_are_checked_against_both_limits() -> None:
    limits = ArchiveLimits(max_entries=2, max_bytes=100)

    check_totals(2, 100, limits)
    with pytest.raises(ArchiveTooLargeError):
        check_totals(3, 10, limits)
    with pytest.raises(ArchiveTooLargeError):
        check_totals(1, 101, limits)


def test_a_seven_zip_listing_with_a_symlink_is_rejected() -> None:
    listing = "Path = link\nSize = 10\nAttributes = A_ lrwxrwxrwx\n"

    with pytest.raises(UnsafeArchiveError):
        check_seven_zip_listing(listing, ArchiveLimits(10, 1000))


def test_a_seven_zip_listing_with_a_traversal_path_is_rejected() -> None:
    listing = "Path = ../escape.txt\nSize = 10\nAttributes = A_ -rw-r--r--\n"

    with pytest.raises(UnsafeArchiveError):
        check_seven_zip_listing(listing, ArchiveLimits(10, 1000))


def test_an_ordinary_seven_zip_listing_passes() -> None:
    listing = (
        "Path = a.txt\nSize = 4\nAttributes = A_ -rw-r--r--\n\n"
        "Path = sub\nAttributes = D_ drwxr-xr-x\n"
    )

    check_seven_zip_listing(listing, ArchiveLimits(10, 1000))


@requires_sevenzip
async def test_zip_repacks_into_seven_zip_and_back(tmp_path: Path) -> None:
    packed = await convert(
        make_context(tmp_path, source_file(tmp_path, "a.zip", zip_bytes(TREE)), ("zip", "7z"))
    )
    assert packed.read_bytes().startswith(b"7z\xbc\xaf\x27\x1c")

    unpacked = await convert(make_context(tmp_path / "back", packed, ("7z", "zip")))

    assert read_zip(unpacked) == TREE


# --- ffmpeg still runs through the same dispatch ---------------------------


@requires_ffmpeg
async def test_audio_still_converts_through_the_ffmpeg_engine(
    tmp_path: Path, sample_wav: Path
) -> None:
    output = await convert(make_context(tmp_path, sample_wav, ("wav", "mp3")))

    assert output.stat().st_size > 0


@requires_ffmpeg
async def test_video_converts_to_audio_through_the_ffmpeg_engine(
    tmp_path: Path, sample_mp4: Path
) -> None:
    output = await convert(make_context(tmp_path, sample_mp4, ("mp4", "mp3")))

    assert output.stat().st_size > 0


@requires_ffmpeg
async def test_a_cancelled_media_conversion_raises(tmp_path: Path, sample_mp4: Path) -> None:
    context = make_context(tmp_path, sample_mp4, ("mp4", "webm"), cancel=lambda: True)

    with pytest.raises(ConversionCancelledError):
        await convert(context)
