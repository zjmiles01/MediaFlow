"""Works out which registry input format a staged upload is, without assuming it is media."""

import asyncio
import zipfile
from dataclasses import dataclass
from pathlib import Path

from app.core.config import Settings
from app.core.errors import EmptyUploadError, UnsupportedInputFormatError
from app.media.ffmpeg import probe_media
from app.media.registry import INPUT_FORMATS, InputFormat, match_extension
from app.models.enums import MediaType

HEADER_BYTES = 8192
OLE2_HEADER_BYTES = 65536
MEDIA = "media"  # sentinel: ffprobe decides which container it really is

TEXT_FORMATS = ("txt", "md", "html", "csv")
MEDIA_TYPES = (MediaType.VIDEO, MediaType.AUDIO)

MAGIC: tuple[tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
    (b"II*\x00", "tiff"),
    (b"MM\x00*", "tiff"),
    (b"\x00\x00\x01\x00", "ico"),
    (b"BM", "bmp"),
    (b"{\\rtf", "rtf"),
    (b"7z\xbc\xaf\x27\x1c", "7z"),
    (b"\x1aE\xdf\xa3", MEDIA),
    (b"OggS", MEDIA),
    (b"FORM", MEDIA),
    (b"FLV\x01", MEDIA),
    (b"fLaC", MEDIA),
    (b"ID3", MEDIA),
    (b"\x00\x00\x01\xba", MEDIA),
    (b"\x00\x00\x01\xb3", MEDIA),
    (b"\x30\x26\xb2\x75\x8e\x66\xcf\x11", MEDIA),
    (b"\xff\xfb", MEDIA),
    (b"\xff\xf3", MEDIA),
    (b"\xff\xf2", MEDIA),
    (b"\xff\xf1", MEDIA),
    (b"\xff\xf9", MEDIA),
    (b"\x0b\x77", MEDIA),
)

# ISO base media files all start with a ftyp box; the brand separates images from video
HEIC_BRANDS = (b"heic", b"heix", b"heim", b"heis", b"mif1", b"msf1")
AVIF_BRANDS = (b"avif", b"avis")

# OLE2 compound files share one magic number; their stream names tell the applications apart
OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
OLE2_STREAMS: tuple[tuple[bytes, str], ...] = (
    ("WordDocument".encode("utf-16-le"), "doc"),
    ("PowerPoint Document".encode("utf-16-le"), "ppt"),
    ("Workbook".encode("utf-16-le"), "xls"),
    ("Book".encode("utf-16-le"), "xls"),
)

ZIP_MIMETYPES: dict[bytes, str] = {
    b"application/vnd.oasis.opendocument.text": "odt",
    b"application/vnd.oasis.opendocument.spreadsheet": "ods",
    b"application/vnd.oasis.opendocument.presentation": "odp",
}
ZIP_PREFIXES: tuple[tuple[str, str], ...] = (
    ("word/", "docx"),
    ("xl/", "xlsx"),
    ("ppt/", "pptx"),
)


@dataclass(frozen=True, slots=True)
class SourceIdentity:
    input_format: InputFormat
    media_type: MediaType
    duration_seconds: float | None = None


async def identify_source(settings: Settings, path: Path, *, original_name: str) -> SourceIdentity:
    name = await asyncio.to_thread(sniff, path, original_name)
    if name is None:
        raise UnsupportedInputFormatError(
            f"MediaFlow cannot convert {Path(original_name).name}: unsupported file type."
        )
    if name == MEDIA:
        probe = await probe_media(settings, path, original_name=original_name)
        return SourceIdentity(probe.input_format, probe.media_type, probe.duration_seconds)
    fmt = INPUT_FORMATS[name]
    return SourceIdentity(fmt, fmt.media_type)


def sniff(path: Path, original_name: str) -> str | None:
    """Name the input format a file's own bytes claim to be, or None when nothing fits."""
    with path.open("rb") as handle:
        header = handle.read(HEADER_BYTES)
    if not header:
        raise EmptyUploadError

    extension = match_extension(original_name)
    if header.startswith(b"PK\x03\x04"):
        return _sniff_zip(path)
    if header.startswith(OLE2_MAGIC):
        return _sniff_ole2(path)
    if header.startswith(b"\x1f\x8b"):
        return "targz" if extension in (".tar.gz", ".tgz") else "gz"
    if header[:4] == b"RIFF":
        return "webp" if header[8:12] == b"WEBP" else MEDIA
    if header[4:8] == b"ftyp":
        return _sniff_ftyp(header[8:12])
    if header[257:262] == b"ustar":
        return "tar"
    for magic, name in MAGIC:
        if header.startswith(magic):
            return name
    if _is_text(header):
        return _extension_format(extension, ())
    return MEDIA if _extension_format(extension, MEDIA_TYPES) else None


def _sniff_ftyp(brand: bytes) -> str:
    if brand in AVIF_BRANDS:
        return "avif"
    if brand in HEIC_BRANDS:
        return "heic"
    return MEDIA


def _extension_format(extension: str | None, allowed: tuple[MediaType, ...]) -> str | None:
    if extension is None:
        return None
    names = TEXT_FORMATS if not allowed else tuple(INPUT_FORMATS)
    for name in names:
        fmt = INPUT_FORMATS[name]
        if extension in fmt.extensions and (not allowed or fmt.media_type in allowed):
            return fmt.name
    return None


def _is_text(header: bytes) -> bool:
    if b"\x00" in header:
        return False
    try:
        header.decode("utf-8")
    except UnicodeDecodeError:
        # a multi-byte character can straddle the end of the header window
        try:
            header[:-3].decode("utf-8")
        except UnicodeDecodeError:
            return False
    return True


def _sniff_zip(path: Path) -> str | None:
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if "mimetype" in names:
                mimetype = archive.read("mimetype")[:64].strip()
                if mimetype in ZIP_MIMETYPES:
                    return ZIP_MIMETYPES[mimetype]
            for prefix, name in ZIP_PREFIXES:
                if any(entry.startswith(prefix) for entry in names):
                    return name
    except (zipfile.BadZipFile, OSError):
        return None
    return "zip"


def _sniff_ole2(path: Path) -> str | None:
    with path.open("rb") as handle:
        header = handle.read(OLE2_HEADER_BYTES)
    return next((name for marker, name in OLE2_STREAMS if marker in header), None)
