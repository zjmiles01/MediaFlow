from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.errors import EmptyUploadError, UnsupportedInputFormatError
from app.media.identify import MEDIA, identify_source, sniff
from app.models.enums import MediaType
from tests.conftest import requires_ffmpeg
from tests.fixtures import (
    CSV,
    HTML,
    MARKDOWN,
    PLAIN_TEXT,
    gzip_bytes,
    ole2_bytes,
    ooxml_bytes,
    opendocument_bytes,
    png_bytes,
    tar_bytes,
    zip_bytes,
)


def write(tmp_path: Path, name: str, payload: bytes | str) -> Path:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload.encode() if isinstance(payload, str) else payload)
    return path


@pytest.mark.parametrize(
    ("name", "payload", "expected"),
    [
        ("shot.png", png_bytes(), "png"),
        ("shot.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 32, "jpg"),
        ("shot.gif", b"GIF89a" + b"\x00" * 32, "gif"),
        ("shot.bmp", b"BM" + b"\x00" * 32, "bmp"),
        ("shot.tif", b"II*\x00" + b"\x00" * 32, "tiff"),
        ("icon.ico", b"\x00\x00\x01\x00" + b"\x00" * 32, "ico"),
        ("shot.webp", b"RIFF\x10\x00\x00\x00WEBPVP8 ", "webp"),
        ("shot.avif", b"\x00\x00\x00 ftypavif" + b"\x00" * 16, "avif"),
        ("photo.heic", b"\x00\x00\x00 ftypheic" + b"\x00" * 16, "heic"),
        ("report.docx", ooxml_bytes("word"), "docx"),
        ("sheet.xlsx", ooxml_bytes("xl"), "xlsx"),
        ("deck.pptx", ooxml_bytes("ppt"), "pptx"),
        ("report.odt", opendocument_bytes(b"application/vnd.oasis.opendocument.text"), "odt"),
        (
            "sheet.ods",
            opendocument_bytes(b"application/vnd.oasis.opendocument.spreadsheet"),
            "ods",
        ),
        (
            "deck.odp",
            opendocument_bytes(b"application/vnd.oasis.opendocument.presentation"),
            "odp",
        ),
        ("report.doc", ole2_bytes("WordDocument"), "doc"),
        ("sheet.xls", ole2_bytes("Workbook"), "xls"),
        ("deck.ppt", ole2_bytes("PowerPoint Document"), "ppt"),
        ("note.rtf", b"{\\rtf1\\ansi hello}", "rtf"),
        ("note.txt", PLAIN_TEXT, "txt"),
        ("note.md", MARKDOWN, "md"),
        ("page.html", HTML, "html"),
        ("rows.csv", CSV, "csv"),
        ("files.zip", zip_bytes({"a.txt": b"a"}), "zip"),
        ("files.tar", tar_bytes({"a.txt": b"a"}), "tar"),
        ("files.tar.gz", gzip_bytes(b"payload"), "targz"),
        ("notes.gz", gzip_bytes(b"payload"), "gz"),
        ("bundle.7z", b"7z\xbc\xaf\x27\x1c" + b"\x00" * 32, "7z"),
    ],
)
def test_sniff_names_the_format_from_the_bytes(
    tmp_path: Path, name: str, payload: bytes | str, expected: str
) -> None:
    assert sniff(write(tmp_path, name, payload), name) == expected


@pytest.mark.parametrize(
    ("name", "payload"),
    [
        ("clip.mp4", b"\x00\x00\x00 ftypisom" + b"\x00" * 16),
        ("tone.wav", b"RIFF\x24\x00\x00\x00WAVEfmt "),
        ("clip.mkv", b"\x1aE\xdf\xa3" + b"\x00" * 32),
        ("tone.mp3", b"ID3\x03\x00" + b"\x00" * 32),
        ("tone.flac", b"fLaC" + b"\x00" * 32),
        ("clip.wmv", b"\x30\x26\xb2\x75\x8e\x66\xcf\x11" + b"\x00" * 32),
        ("clip.flv", b"FLV\x01\x05" + b"\x00" * 32),
    ],
)
def test_media_containers_are_left_to_ffprobe(tmp_path: Path, name: str, payload: bytes) -> None:
    assert sniff(write(tmp_path, name, payload), name) == MEDIA


def test_an_unknown_binary_is_rejected(tmp_path: Path) -> None:
    binary = write(tmp_path, "thing.bin", b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 64)

    assert sniff(binary, "thing.bin") is None


def test_text_with_an_unsupported_extension_is_rejected(tmp_path: Path) -> None:
    assert sniff(write(tmp_path, "notes.log", "plain text"), "notes.log") is None


def test_an_empty_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(EmptyUploadError):
        sniff(write(tmp_path, "empty.txt", b""), "empty.txt")


def test_a_disguised_document_is_detected_from_its_content(tmp_path: Path) -> None:
    # the extension claims a spreadsheet, the bytes say Word
    assert sniff(write(tmp_path, "sheet.xlsx", ooxml_bytes("word")), "sheet.xlsx") == "docx"


def test_a_zip_that_is_not_an_office_file_stays_an_archive(tmp_path: Path) -> None:
    assert sniff(write(tmp_path, "photos.zip", zip_bytes({"a.png": png_bytes()})), "x.zip") == "zip"


async def test_identify_returns_the_category_without_probing(tmp_path: Path) -> None:
    identity = await identify_source(
        Settings(), write(tmp_path, "shot.png", png_bytes()), original_name="shot.png"
    )

    assert identity.input_format.name == "png"
    assert identity.media_type is MediaType.IMAGE
    assert identity.duration_seconds is None


async def test_identify_rejects_an_unsupported_file(tmp_path: Path) -> None:
    with pytest.raises(UnsupportedInputFormatError):
        await identify_source(
            Settings(), write(tmp_path, "a.bin", b"\x7fELF" + b"\x00" * 64), original_name="a.bin"
        )


@requires_ffmpeg
async def test_identify_probes_real_media(settings: Settings, sample_wav: Path) -> None:
    identity = await identify_source(settings, sample_wav, original_name=sample_wav.name)

    assert identity.input_format.name == "wav"
    assert identity.media_type is MediaType.AUDIO
    assert identity.duration_seconds is not None
