import io
import logging
import uuid
import zipfile
from collections.abc import AsyncIterator
from dataclasses import dataclass

from app.media.filenames import sanitize_filename, sanitize_stem
from app.models import Folder, MediaFile, MediaFileKind
from app.storage import Storage

logger = logging.getLogger(__name__)

READ_CHUNK_BYTES = 256 * 1024
OUTPUT_DIR_NAME = "converted"
MAX_DEPTH = 32


@dataclass(frozen=True, slots=True)
class ArchiveEntry:
    path: str
    storage_key: str


class _ChunkBuffer(io.RawIOBase):
    def __init__(self) -> None:
        self._chunks: list[bytes] = []
        self._offset = 0

    def writable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return False

    def write(self, data) -> int:
        payload = bytes(data)
        self._chunks.append(payload)
        self._offset += len(payload)
        return len(payload)

    def tell(self) -> int:
        return self._offset

    def drain(self) -> bytes:
        payload = b"".join(self._chunks)
        self._chunks.clear()
        return payload


def folder_paths(folders: list[Folder]) -> dict[uuid.UUID, str]:
    by_id = {folder.id: folder for folder in folders}
    resolved: dict[uuid.UUID, str] = {}

    def resolve(folder: Folder) -> str:
        if folder.id in resolved:
            return resolved[folder.id]
        segments = []
        current: Folder | None = folder
        seen: set[uuid.UUID] = set()
        while current is not None and len(segments) < MAX_DEPTH and current.id not in seen:
            seen.add(current.id)
            segments.append(sanitize_stem(current.name))
            current = by_id.get(current.parent_id) if current.parent_id else None
        resolved[folder.id] = "/".join(reversed(segments))
        return resolved[folder.id]

    for folder in folders:
        resolve(folder)
    return resolved


def build_entries(
    workspace_name: str, folders: list[Folder], files: list[MediaFile]
) -> list[ArchiveEntry]:
    root = sanitize_stem(workspace_name)
    paths = folder_paths(folders)
    entries: list[ArchiveEntry] = []
    used: set[str] = set()

    for media_file in files:
        parts = [root]
        if media_file.folder_id is not None:
            folder_path = paths.get(media_file.folder_id)
            if folder_path:
                parts.append(folder_path)
        if media_file.kind is MediaFileKind.OUTPUT:
            parts.append(OUTPUT_DIR_NAME)
        parts.append(sanitize_filename(media_file.display_name))
        entries.append(
            ArchiveEntry(path=_unique("/".join(parts), used), storage_key=media_file.storage_key)
        )

    return entries


def _unique(path: str, used: set[str]) -> str:
    if path not in used:
        used.add(path)
        return path
    stem, _, extension = path.rpartition(".")
    base, suffix = (stem, f".{extension}") if stem else (path, "")
    counter = 2
    while f"{base} ({counter}){suffix}" in used:
        counter += 1
    unique = f"{base} ({counter}){suffix}"
    used.add(unique)
    return unique


async def stream_archive(storage: Storage, entries: list[ArchiveEntry]) -> AsyncIterator[bytes]:
    buffer = _ChunkBuffer()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for entry in entries:
            if not await storage.exists(entry.storage_key):
                logger.warning("skipping archive entry with no stored object: %s", entry.path)
                continue
            with archive.open(zipfile.ZipInfo(entry.path), "w") as target:
                async for chunk in storage.stream(entry.storage_key, READ_CHUNK_BYTES):
                    target.write(chunk)
                    if payload := buffer.drain():
                        yield payload
            if payload := buffer.drain():
                yield payload
    if payload := buffer.drain():
        yield payload


def archive_filename(workspace_name: str) -> str:
    return f"{sanitize_stem(workspace_name)}.zip"
