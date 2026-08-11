import re
import unicodedata
from pathlib import PurePosixPath

MAX_STEM_LENGTH = 80
FALLBACK_STEM = "media"

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
_REPEATS = re.compile(r"[-_.]{2,}")
_EXTENSION = re.compile(r"^\.[A-Za-z0-9]{1,12}$")


def sanitize_stem(original_name: str) -> str:
    name = PurePosixPath(original_name.replace("\\", "/")).name
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    stem = PurePosixPath(name).stem
    stem = _REPEATS.sub("_", _UNSAFE.sub("_", stem)).strip("._-")
    return stem[:MAX_STEM_LENGTH] or FALLBACK_STEM


def build_output_filename(original_name: str, extension: str) -> str:
    return f"{sanitize_stem(original_name)}.{extension}"


def sanitize_filename(original_name: str) -> str:
    name = PurePosixPath(original_name.replace("\\", "/")).name
    suffix = PurePosixPath(name).suffix.lower()
    stem = sanitize_stem(name)
    return f"{stem}{suffix}" if _EXTENSION.match(suffix) else stem
