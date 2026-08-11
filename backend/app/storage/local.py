import asyncio
import shutil
from collections.abc import AsyncIterator
from pathlib import Path

from app.storage.base import (
    STREAM_CHUNK_BYTES,
    InvalidStorageKeyError,
    ObjectInfo,
    Storage,
    StorageObjectNotFoundError,
    validate_storage_key,
)


class LocalStorage(Storage):
    def __init__(self, root: Path | str) -> None:
        self._root = Path(root).expanduser().resolve()

    @property
    def root(self) -> Path:
        return self._root

    def ensure_root(self) -> None:
        self._root.mkdir(parents=True, exist_ok=True)

    async def save(self, key: str, data: bytes | Path) -> int:
        return await asyncio.to_thread(self._save, key, data)

    async def download_to(self, key: str, destination: Path) -> int:
        return await asyncio.to_thread(self._download_to, key, destination)

    async def stream(self, key: str, chunk_size: int = STREAM_CHUNK_BYTES) -> AsyncIterator[bytes]:
        path = self._require(key)
        with path.open("rb") as handle:
            while chunk := await asyncio.to_thread(handle.read, chunk_size):
                yield chunk

    async def head(self, key: str) -> ObjectInfo | None:
        return await asyncio.to_thread(self._head, key)

    async def delete(self, key: str) -> bool:
        return await asyncio.to_thread(self._delete, key)

    def local_path(self, key: str) -> Path | None:
        path = self._path_for(key)
        return path if path.is_file() else None

    def _save(self, key: str, data: bytes | Path) -> int:
        path = self._path_for(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes | bytearray):
            path.write_bytes(data)
        else:
            with Path(data).open("rb") as source, path.open("wb") as target:
                shutil.copyfileobj(source, target, STREAM_CHUNK_BYTES)
        return path.stat().st_size

    def _download_to(self, key: str, destination: Path) -> int:
        path = self._require(key)
        with path.open("rb") as source, destination.open("wb") as target:
            shutil.copyfileobj(source, target, STREAM_CHUNK_BYTES)
        return destination.stat().st_size

    def _head(self, key: str) -> ObjectInfo | None:
        path = self._path_for(key)
        return ObjectInfo(key=key, size_bytes=path.stat().st_size) if path.is_file() else None

    def _delete(self, key: str) -> bool:
        path = self._path_for(key)
        if not path.is_file():
            return False
        path.unlink()
        return True

    def _path_for(self, key: str) -> Path:
        path = self._root.joinpath(validate_storage_key(key))
        resolved = self._resolve_without_following_missing(path)
        if self._root not in resolved.parents:
            raise InvalidStorageKeyError(f"storage key escapes the storage root: {key!r}")
        return resolved

    def _resolve_without_following_missing(self, path: Path) -> Path:
        # resolves symlinks on existing ancestors so links cannot point outside the root
        existing = path
        while not existing.exists() and existing != existing.parent:
            existing = existing.parent
        return existing.resolve().joinpath(path.relative_to(existing))

    def _require(self, key: str) -> Path:
        path = self._path_for(key)
        if not path.is_file():
            raise StorageObjectNotFoundError(f"no stored object for key {key!r}")
        return path
