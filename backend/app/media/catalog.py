"""Format and conversion data. Every pair here was verified against the installed runtime."""

from dataclasses import dataclass
from enum import StrEnum

from app.models.enums import MediaType


class Engine(StrEnum):
    FFMPEG = "ffmpeg"
    IMAGE = "image"
    OFFICE = "office"
    DOCUMENT = "document"
    ARCHIVE = "archive"


@dataclass(frozen=True, slots=True)
class FfmpegOptions:
    muxer: str
    args: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ImageOptions:
    args: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class OfficeOptions:
    filter_name: str


@dataclass(frozen=True, slots=True)
class DocumentOptions:
    reader: str
    writer: str
    args: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ArchiveOptions:
    kind: str


ConverterOptions = FfmpegOptions | ImageOptions | OfficeOptions | DocumentOptions | ArchiveOptions


@dataclass(frozen=True, slots=True)
class InputFormat:
    name: str
    label: str
    media_type: MediaType
    extensions: tuple[str, ...]
    probe_names: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class OutputFormat:
    name: str
    label: str
    media_type: MediaType
    extension: str
    content_type: str


H264 = ("-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p")
VP9 = ("-c:v", "libvpx-vp9", "-crf", "34", "-b:v", "0", "-deadline", "good", "-cpu-used", "4")
MPEG4 = ("-c:v", "mpeg4", "-vtag", "xvid", "-qscale:v", "5")
AAC = ("-c:a", "aac", "-b:a", "192k")
OPUS = ("-c:a", "libopus", "-b:a", "128k")
LAME = ("-c:a", "libmp3lame", "-b:a", "192k")
FASTSTART = ("-movflags", "+faststart")
NO_VIDEO = ("-vn",)

VIDEO_INPUTS: tuple[InputFormat, ...] = (
    InputFormat("mov", "MOV", MediaType.VIDEO, (".mov", ".qt"), ("mov",)),
    InputFormat("mp4", "MP4", MediaType.VIDEO, (".mp4",), ("mp4",)),
    InputFormat("m4v", "M4V", MediaType.VIDEO, (".m4v",), ("mp4",)),
    InputFormat("mkv", "MKV", MediaType.VIDEO, (".mkv",), ("matroska",)),
    InputFormat("webm", "WebM", MediaType.VIDEO, (".webm",), ("webm",)),
    InputFormat("avi", "AVI", MediaType.VIDEO, (".avi",), ("avi",)),
    InputFormat("flv", "FLV", MediaType.VIDEO, (".flv",), ("flv",)),
    InputFormat("wmv", "WMV", MediaType.VIDEO, (".wmv",), ("asf",)),
    InputFormat("mpg", "MPEG", MediaType.VIDEO, (".mpg", ".mpeg"), ("mpeg",)),
    InputFormat("3gp", "3GP", MediaType.VIDEO, (".3gp",), ("3gp",)),
)

AUDIO_INPUTS: tuple[InputFormat, ...] = (
    InputFormat("mp3", "MP3", MediaType.AUDIO, (".mp3",), ("mp3",)),
    InputFormat("wav", "WAV", MediaType.AUDIO, (".wav",), ("wav",)),
    InputFormat("m4a", "M4A", MediaType.AUDIO, (".m4a",), ("m4a", "mp4", "mov")),
    InputFormat("aac", "AAC", MediaType.AUDIO, (".aac",), ("aac",)),
    InputFormat("flac", "FLAC", MediaType.AUDIO, (".flac",), ("flac",)),
    InputFormat("ogg", "OGG", MediaType.AUDIO, (".ogg", ".oga"), ("ogg",)),
    InputFormat("opus", "Opus", MediaType.AUDIO, (".opus",), ("ogg",)),
    InputFormat("wma", "WMA", MediaType.AUDIO, (".wma",), ("asf",)),
    InputFormat("aiff", "AIFF", MediaType.AUDIO, (".aiff", ".aif"), ("aiff",)),
    InputFormat("ac3", "AC3", MediaType.AUDIO, (".ac3",), ("ac3",)),
)

VIDEO_OUTPUTS: dict[str, tuple[OutputFormat, FfmpegOptions]] = {
    "mp4": (
        OutputFormat("mp4", "MP4 (H.264 / AAC)", MediaType.VIDEO, "mp4", "video/mp4"),
        FfmpegOptions("mp4", (*H264, *AAC, *FASTSTART)),
    ),
    "mov": (
        OutputFormat("mov", "MOV (H.264 / AAC)", MediaType.VIDEO, "mov", "video/quicktime"),
        FfmpegOptions("mov", (*H264, *AAC)),
    ),
    "m4v": (
        OutputFormat("m4v", "M4V (H.264 / AAC)", MediaType.VIDEO, "m4v", "video/x-m4v"),
        FfmpegOptions("mp4", (*H264, *AAC, *FASTSTART)),
    ),
    "mkv": (
        OutputFormat("mkv", "MKV (H.264 / AAC)", MediaType.VIDEO, "mkv", "video/x-matroska"),
        FfmpegOptions("matroska", (*H264, *AAC)),
    ),
    "webm": (
        OutputFormat("webm", "WebM (VP9 / Opus)", MediaType.VIDEO, "webm", "video/webm"),
        FfmpegOptions("webm", (*VP9, *OPUS)),
    ),
    "avi": (
        OutputFormat("avi", "AVI (MPEG-4 / MP3)", MediaType.VIDEO, "avi", "video/x-msvideo"),
        FfmpegOptions("avi", (*MPEG4, *LAME)),
    ),
    "flv": (
        OutputFormat("flv", "FLV (H.264 / AAC)", MediaType.VIDEO, "flv", "video/x-flv"),
        FfmpegOptions("flv", (*H264, *AAC, "-ar", "44100")),
    ),
    "wmv": (
        OutputFormat("wmv", "WMV (WMV8 / WMA2)", MediaType.VIDEO, "wmv", "video/x-ms-wmv"),
        FfmpegOptions("asf", ("-c:v", "wmv2", "-b:v", "1500k", "-c:a", "wmav2", "-b:a", "192k")),
    ),
    "mpg": (
        OutputFormat("mpg", "MPEG (MPEG-2 / MP2)", MediaType.VIDEO, "mpg", "video/mpeg"),
        FfmpegOptions(
            "mpeg",
            ("-c:v", "mpeg2video", "-qscale:v", "5", "-c:a", "mp2", "-b:a", "192k", "-ar", "48000"),
        ),
    ),
    "3gp": (
        OutputFormat("3gp", "3GP (H.264 / AAC)", MediaType.VIDEO, "3gp", "video/3gpp"),
        FfmpegOptions("3gp", (*H264, *AAC, "-ar", "44100")),
    ),
}

AUDIO_OUTPUTS: dict[str, tuple[OutputFormat, FfmpegOptions]] = {
    "mp3": (
        OutputFormat("mp3", "MP3", MediaType.AUDIO, "mp3", "audio/mpeg"),
        FfmpegOptions("mp3", (*NO_VIDEO, "-c:a", "libmp3lame", "-q:a", "2")),
    ),
    "wav": (
        OutputFormat("wav", "WAV (PCM 16-bit)", MediaType.AUDIO, "wav", "audio/wav"),
        FfmpegOptions("wav", (*NO_VIDEO, "-c:a", "pcm_s16le")),
    ),
    "m4a": (
        OutputFormat("m4a", "M4A (AAC)", MediaType.AUDIO, "m4a", "audio/mp4"),
        FfmpegOptions("ipod", (*NO_VIDEO, *AAC, *FASTSTART)),
    ),
    "aac": (
        OutputFormat("aac", "AAC", MediaType.AUDIO, "aac", "audio/aac"),
        FfmpegOptions("adts", (*NO_VIDEO, *AAC)),
    ),
    "flac": (
        OutputFormat("flac", "FLAC", MediaType.AUDIO, "flac", "audio/flac"),
        FfmpegOptions("flac", (*NO_VIDEO, "-c:a", "flac")),
    ),
    "ogg": (
        OutputFormat("ogg", "OGG (Vorbis)", MediaType.AUDIO, "ogg", "audio/ogg"),
        FfmpegOptions("ogg", (*NO_VIDEO, "-c:a", "libvorbis", "-q:a", "5")),
    ),
    "opus": (
        OutputFormat("opus", "Opus", MediaType.AUDIO, "opus", "audio/opus"),
        FfmpegOptions("opus", (*NO_VIDEO, *OPUS)),
    ),
    "wma": (
        OutputFormat("wma", "WMA", MediaType.AUDIO, "wma", "audio/x-ms-wma"),
        FfmpegOptions("asf", (*NO_VIDEO, "-c:a", "wmav2", "-b:a", "192k")),
    ),
    "aiff": (
        OutputFormat("aiff", "AIFF (PCM 16-bit)", MediaType.AUDIO, "aiff", "audio/aiff"),
        FfmpegOptions("aiff", (*NO_VIDEO, "-c:a", "pcm_s16be")),
    ),
    "ac3": (
        OutputFormat("ac3", "AC3", MediaType.AUDIO, "ac3", "audio/ac3"),
        FfmpegOptions("ac3", (*NO_VIDEO, "-c:a", "ac3", "-b:a", "192k", "-ar", "48000")),
    ),
}

FLATTEN = ("-background", "white", "-alpha", "remove", "-alpha", "off")

IMAGE_INPUTS: tuple[InputFormat, ...] = (
    InputFormat("png", "PNG", MediaType.IMAGE, (".png",)),
    InputFormat("jpg", "JPEG", MediaType.IMAGE, (".jpg", ".jpeg")),
    InputFormat("webp", "WebP", MediaType.IMAGE, (".webp",)),
    InputFormat("gif", "GIF", MediaType.IMAGE, (".gif",)),
    InputFormat("bmp", "BMP", MediaType.IMAGE, (".bmp",)),
    InputFormat("tiff", "TIFF", MediaType.IMAGE, (".tiff", ".tif")),
    InputFormat("avif", "AVIF", MediaType.IMAGE, (".avif",)),
    InputFormat("heic", "HEIC", MediaType.IMAGE, (".heic", ".heif")),
    InputFormat("ico", "ICO", MediaType.IMAGE, (".ico",)),
)

IMAGE_OUTPUTS: dict[str, tuple[OutputFormat, ImageOptions]] = {
    "png": (
        OutputFormat("png", "PNG", MediaType.IMAGE, "png", "image/png"),
        ImageOptions(("-strip",)),
    ),
    "jpg": (
        OutputFormat("jpg", "JPEG", MediaType.IMAGE, "jpg", "image/jpeg"),
        ImageOptions((*FLATTEN, "-quality", "90", "-strip")),
    ),
    "webp": (
        OutputFormat("webp", "WebP", MediaType.IMAGE, "webp", "image/webp"),
        ImageOptions(("-quality", "82", "-strip")),
    ),
    "gif": (
        OutputFormat("gif", "GIF", MediaType.IMAGE, "gif", "image/gif"),
        ImageOptions(("-strip",)),
    ),
    "bmp": (
        OutputFormat("bmp", "BMP", MediaType.IMAGE, "bmp", "image/bmp"),
        ImageOptions((*FLATTEN, "-strip")),
    ),
    "tiff": (
        OutputFormat("tiff", "TIFF", MediaType.IMAGE, "tiff", "image/tiff"),
        ImageOptions(("-compress", "lzw", "-strip")),
    ),
    "avif": (
        OutputFormat("avif", "AVIF", MediaType.IMAGE, "avif", "image/avif"),
        ImageOptions(("-quality", "60", "-strip")),
    ),
    "heic": (
        OutputFormat("heic", "HEIC", MediaType.IMAGE, "heic", "image/heic"),
        ImageOptions(("-quality", "60", "-strip")),
    ),
    "ico": (
        OutputFormat("ico", "ICO", MediaType.IMAGE, "ico", "image/x-icon"),
        ImageOptions(("-background", "none", "-define", "icon:auto-resize=256,128,64,48,32,16")),
    ),
}

DOCUMENT_INPUTS: tuple[InputFormat, ...] = (
    InputFormat("docx", "DOCX", MediaType.DOCUMENT, (".docx",)),
    InputFormat("doc", "DOC", MediaType.DOCUMENT, (".doc",)),
    InputFormat("odt", "ODT", MediaType.DOCUMENT, (".odt",)),
    InputFormat("rtf", "RTF", MediaType.DOCUMENT, (".rtf",)),
    InputFormat("txt", "TXT", MediaType.DOCUMENT, (".txt",)),
    InputFormat("html", "HTML", MediaType.DOCUMENT, (".html", ".htm")),
    InputFormat("md", "Markdown", MediaType.DOCUMENT, (".md", ".markdown")),
)

SPREADSHEET_INPUTS: tuple[InputFormat, ...] = (
    InputFormat("xlsx", "XLSX", MediaType.SPREADSHEET, (".xlsx",)),
    InputFormat("xls", "XLS", MediaType.SPREADSHEET, (".xls",)),
    InputFormat("ods", "ODS", MediaType.SPREADSHEET, (".ods",)),
    InputFormat("csv", "CSV", MediaType.SPREADSHEET, (".csv",)),
)

PRESENTATION_INPUTS: tuple[InputFormat, ...] = (
    InputFormat("pptx", "PPTX", MediaType.PRESENTATION, (".pptx",)),
    InputFormat("ppt", "PPT", MediaType.PRESENTATION, (".ppt",)),
    InputFormat("odp", "ODP", MediaType.PRESENTATION, (".odp",)),
)

OOXML = "application/vnd.openxmlformats-officedocument"
ODF = "application/vnd.oasis.opendocument"

DOCUMENT_OUTPUTS: dict[str, OutputFormat] = {
    fmt.name: fmt
    for fmt in (
        OutputFormat("pdf", "PDF", MediaType.DOCUMENT, "pdf", "application/pdf"),
        OutputFormat(
            "docx", "DOCX", MediaType.DOCUMENT, "docx", f"{OOXML}.wordprocessingml.document"
        ),
        OutputFormat("doc", "DOC", MediaType.DOCUMENT, "doc", "application/msword"),
        OutputFormat("odt", "ODT", MediaType.DOCUMENT, "odt", f"{ODF}.text"),
        OutputFormat("rtf", "RTF", MediaType.DOCUMENT, "rtf", "application/rtf"),
        OutputFormat("txt", "TXT", MediaType.DOCUMENT, "txt", "text/plain"),
        OutputFormat("html", "HTML", MediaType.DOCUMENT, "html", "text/html"),
        OutputFormat("md", "Markdown", MediaType.DOCUMENT, "md", "text/markdown"),
    )
}

SPREADSHEET_OUTPUTS: dict[str, OutputFormat] = {
    fmt.name: fmt
    for fmt in (
        OutputFormat("xlsx", "XLSX", MediaType.SPREADSHEET, "xlsx", f"{OOXML}.spreadsheetml.sheet"),
        OutputFormat("xls", "XLS", MediaType.SPREADSHEET, "xls", "application/vnd.ms-excel"),
        OutputFormat("ods", "ODS", MediaType.SPREADSHEET, "ods", f"{ODF}.spreadsheet"),
        OutputFormat("csv", "CSV", MediaType.SPREADSHEET, "csv", "text/csv"),
    )
}

PRESENTATION_OUTPUTS: dict[str, OutputFormat] = {
    fmt.name: fmt
    for fmt in (
        OutputFormat(
            "pptx", "PPTX", MediaType.PRESENTATION, "pptx", f"{OOXML}.presentationml.presentation"
        ),
        OutputFormat("ppt", "PPT", MediaType.PRESENTATION, "ppt", "application/vnd.ms-powerpoint"),
        OutputFormat("odp", "ODP", MediaType.PRESENTATION, "odp", f"{ODF}.presentation"),
    )
}

# LibreOffice "extension:filter name" arguments, keyed by the module that opens the source
WRITER_FILTERS = {
    "pdf": "pdf:writer_pdf_Export",
    "docx": "docx:MS Word 2007 XML",
    "doc": "doc:MS Word 97",
    "odt": "odt:writer8",
    "rtf": "rtf:Rich Text Format",
    "txt": "txt:Text",
    "html": "html:HTML (StarWriter)",
}
CALC_FILTERS = {
    "pdf": "pdf:calc_pdf_Export",
    "xlsx": "xlsx:Calc MS Excel 2007 XML",
    "xls": "xls:MS Excel 97",
    "ods": "ods:calc8",
    "csv": "csv:Text - txt - csv (StarCalc)",
}
IMPRESS_FILTERS = {
    "pdf": "pdf:impress_pdf_Export",
    "pptx": "pptx:Impress MS PowerPoint 2007 XML",
    "ppt": "ppt:MS PowerPoint 97",
    "odp": "odp:impress8",
}

# Pandoc runs with --sandbox, which rules out its docx and odt writers: they need data files
# the sandbox refuses to read. Markdown therefore converts out to text-shaped targets only.
PANDOC_PAIRS: dict[tuple[str, str], DocumentOptions] = {
    ("md", "html"): DocumentOptions("markdown", "html5", ("-s",)),
    ("md", "txt"): DocumentOptions("markdown", "plain"),
    ("md", "rtf"): DocumentOptions("markdown", "rtf", ("-s",)),
    ("docx", "md"): DocumentOptions("docx", "gfm"),
    ("odt", "md"): DocumentOptions("odt", "gfm"),
    ("html", "md"): DocumentOptions("html", "gfm"),
    ("rtf", "md"): DocumentOptions("rtf", "gfm"),
    ("txt", "md"): DocumentOptions("markdown", "gfm"),
}

ARCHIVE_INPUTS: tuple[InputFormat, ...] = (
    InputFormat("zip", "ZIP", MediaType.ARCHIVE, (".zip",)),
    InputFormat("7z", "7Z", MediaType.ARCHIVE, (".7z",)),
    InputFormat("tar", "TAR", MediaType.ARCHIVE, (".tar",)),
    InputFormat("targz", "TAR.GZ", MediaType.ARCHIVE, (".tar.gz", ".tgz")),
    InputFormat("gz", "GZ", MediaType.ARCHIVE, (".gz",)),
)

ARCHIVE_OUTPUTS: dict[str, tuple[OutputFormat, ArchiveOptions]] = {
    "zip": (
        OutputFormat("zip", "ZIP", MediaType.ARCHIVE, "zip", "application/zip"),
        ArchiveOptions("zip"),
    ),
    "7z": (
        OutputFormat("7z", "7Z", MediaType.ARCHIVE, "7z", "application/x-7z-compressed"),
        ArchiveOptions("7z"),
    ),
    "tar": (
        OutputFormat("tar", "TAR", MediaType.ARCHIVE, "tar", "application/x-tar"),
        ArchiveOptions("tar"),
    ),
    "targz": (
        OutputFormat("targz", "TAR.GZ", MediaType.ARCHIVE, "tar.gz", "application/gzip"),
        ArchiveOptions("targz"),
    ),
}
