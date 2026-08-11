"""Repacks an archive into another container by extracting it into scratch and packing it back.

Nothing an archive claims is trusted: entry paths are validated before extraction and the
extracted tree is walked again afterwards, so only regular files inside the job directory survive.
"""

import asyncio
import gzip
import posixpath
import re
import shutil
import tarfile
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from app.converters.base import ConversionContext, require_output, run_tool
from app.core.config import Settings
from app.core.errors import ArchiveTooLargeError, UnsafeArchiveError
from app.media.ffmpeg import ConversionCancelledError
from app.media.filenames import sanitize_filename
from app.media.registry import ArchiveOptions

EXTRACT_DIR = "archive-extract"
GZIP_FNAME_FLAG = 0x08
COPY_CHUNK_BYTES = 1024 * 1024
DRIVE_LETTER = re.compile(r"^[A-Za-z]:")
ZIP_EPOCH_SECONDS = time.mktime((1980, 1, 1, 0, 0, 0, 0, 1, -1))


@dataclass(frozen=True, slots=True)
class Limits:
    max_entries: int
    max_bytes: int


def check_entry_path(name: str) -> str:
    """Return the safe relative path for an archive entry, or reject the archive."""
    cleaned = name.replace("\\", "/")
    path = PurePosixPath(cleaned)
    if not cleaned.strip("/") or path.is_absolute() or ".." in path.parts:
        raise UnsafeArchiveError(f"The archive entry {name!r} points outside the archive.")
    if DRIVE_LETTER.match(cleaned):
        raise UnsafeArchiveError(f"The archive entry {name!r} is not a relative path.")
    return posixpath.normpath(cleaned)


def check_totals(count: int, total_bytes: int, limits: Limits) -> None:
    if count > limits.max_entries:
        raise ArchiveTooLargeError(f"The archive holds more than {limits.max_entries} entries.")
    if total_bytes > limits.max_bytes:
        raise ArchiveTooLargeError(f"The archive expands to more than {limits.max_bytes} bytes.")


def verify_tree(root: Path, limits: Limits) -> int:
    """Reject anything that is not a plain file living under root, and re-check the real size."""
    count = 0
    total = 0
    for path in root.rglob("*"):
        if path.is_symlink():
            raise UnsafeArchiveError("The archive contains a symbolic link.")
        if path.is_dir():
            continue
        if not path.is_file():
            raise UnsafeArchiveError("The archive contains a special file.")
        if not path.resolve().is_relative_to(root.resolve()):
            raise UnsafeArchiveError("The archive wrote outside its extraction directory.")
        count += 1
        total += path.stat().st_size
        check_totals(count, total, limits)
    if count == 0:
        raise UnsafeArchiveError("The archive contains no files.")
    return count


def extract_zip(source: Path, root: Path, limits: Limits) -> None:
    with zipfile.ZipFile(source) as archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        check_totals(len(infos), sum(info.file_size for info in infos), limits)
        for info in infos:
            destination = root / check_entry_path(info.filename)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as member, destination.open("wb") as handle:
                shutil.copyfileobj(member, handle, COPY_CHUNK_BYTES)


def extract_tar(source: Path, root: Path, limits: Limits, *, compressed: bool) -> None:
    with tarfile.open(source, "r:gz" if compressed else "r:") as archive:
        members = archive.getmembers()
        files = [member for member in members if member.isreg()]
        check_totals(len(files), sum(member.size for member in files), limits)
        for member in members:
            if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                raise UnsafeArchiveError("The archive contains a link or special file.")
            check_entry_path(member.name)
        # the data filter also strips absolute paths, traversal and unsafe permissions
        archive.extractall(root, members=files, filter="data")


def extract_gzip(source: Path, root: Path, limits: Limits) -> None:
    destination = root / _gzip_member_name(source)
    written = 0
    with gzip.open(source, "rb") as member, destination.open("wb") as handle:
        while chunk := member.read(COPY_CHUNK_BYTES):
            written += len(chunk)
            check_totals(1, written, limits)
            handle.write(chunk)


def _gzip_member_name(source: Path) -> str:
    with source.open("rb") as handle:
        header = handle.read(10)
        if len(header) == 10 and header[3] & GZIP_FNAME_FLAG:
            raw = bytearray()
            while (byte := handle.read(1)) not in (b"", b"\x00"):
                raw += byte
            if name := sanitize_filename(raw.decode("utf-8", "replace")):
                return name
    return sanitize_filename(source.stem) or "file"


def build_seven_zip_list_args(settings: Settings, source: Path) -> list[str]:
    return [settings.sevenzip_path, "l", "-ba", "-slt", "--", str(source)]


def build_seven_zip_extract_args(settings: Settings, source: Path, root: Path) -> list[str]:
    return [settings.sevenzip_path, "x", "-bd", "-y", f"-o{root}", "--", str(source)]


def build_seven_zip_add_args(settings: Settings, target: Path) -> list[str]:
    return [settings.sevenzip_path, "a", "-bd", "-y", "-t7z", "--", str(target), "."]


def check_seven_zip_listing(listing: str, limits: Limits) -> None:
    count = 0
    total = 0
    for line in listing.splitlines():
        key, separator, value = line.partition(" = ")
        if not separator:
            continue
        if key == "Path":
            check_entry_path(value)
        elif key == "Attributes" and value.split()[-1:] and value.split()[-1].startswith("l"):
            raise UnsafeArchiveError("The archive contains a symbolic link.")
        elif key == "Size" and value.strip().isdigit():
            count += 1
            total += int(value)
    check_totals(count, total, limits)


async def convert(context: ConversionContext) -> None:
    options = context.spec.options
    assert isinstance(options, ArchiveOptions)
    limits = Limits(
        context.settings.archive_max_entries, context.settings.archive_max_extracted_bytes
    )
    root = context.workdir / EXTRACT_DIR
    root.mkdir(parents=True, exist_ok=True)

    await _extract(context, root, limits)
    await asyncio.to_thread(verify_tree, root, limits)
    if await context.is_cancel_requested():
        raise ConversionCancelledError
    await _pack(context, root, options.kind)
    require_output(context)


async def _extract(context: ConversionContext, root: Path, limits: Limits) -> None:
    source_name = context.spec.source.name
    if source_name == "7z":
        listing = await run_tool(
            build_seven_zip_list_args(context.settings, context.source), context, cwd=root
        )
        await asyncio.to_thread(check_seven_zip_listing, listing, limits)
        await run_tool(
            build_seven_zip_extract_args(context.settings, context.source, root),
            context,
            cwd=root,
        )
        return
    extractors = {
        "zip": lambda: extract_zip(context.source, root, limits),
        "tar": lambda: extract_tar(context.source, root, limits, compressed=False),
        "targz": lambda: extract_tar(context.source, root, limits, compressed=True),
        "gz": lambda: extract_gzip(context.source, root, limits),
    }
    await asyncio.to_thread(extractors[source_name])


async def _pack(context: ConversionContext, root: Path, kind: str) -> None:
    if kind == "7z":
        await run_tool(
            build_seven_zip_add_args(context.settings, context.target), context, cwd=root
        )
        return
    await asyncio.to_thread(_pack_sync, root, context.target, kind)


def _pack_sync(root: Path, target: Path, kind: str) -> None:
    entries = sorted(path for path in root.rglob("*") if path.is_file())
    if kind == "zip":
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in entries:
                info = zipfile.ZipInfo(path.relative_to(root).as_posix(), _zip_time(path))
                info.compress_type = zipfile.ZIP_DEFLATED
                with path.open("rb") as handle, archive.open(info, "w") as member:
                    shutil.copyfileobj(handle, member, COPY_CHUNK_BYTES)
        return
    with tarfile.open(target, "w:gz" if kind == "targz" else "w") as archive:
        for path in entries:
            archive.add(path, path.relative_to(root).as_posix(), filter=_reset_owner)


def _zip_time(path: Path) -> tuple[int, int, int, int, int, int]:
    # ZIP cannot record anything before 1980, and extracted members often carry the epoch
    stamp = time.localtime(max(path.stat().st_mtime, ZIP_EPOCH_SECONDS))
    return stamp[:6]


def _reset_owner(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info
