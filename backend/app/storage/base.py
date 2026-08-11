import posixpath
import re
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

MAX_KEY_LENGTH = 1024
STREAM_CHUNK_BYTES = 1024 * 1024
SAFE_EXTENSION = re.compile(r"^\.[A-Za-z0-9]{1,12}$")
_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class StorageError(RuntimeError):
    pass


class InvalidStorageKeyError(StorageError):
    pass


class StorageObjectNotFoundError(StorageError):
    pass


def validate_storage_key(key: str) -> str:
    if not key or len(key) > MAX_KEY_LENGTH:
        raise InvalidStorageKeyError("storage key must be between 1 and 1024 characters")
    if "\x00" in key or "\\" in key:
        raise InvalidStorageKeyError("storage key contains illegal characters")
    if key.startswith("/") or key != posixpath.normpath(key):
        raise InvalidStorageKeyError("storage key must be a normalized relative path")
    segments = PurePosixPath(key).parts
    if not segments or any(not _SAFE_SEGMENT.match(segment) for segment in segments):
        raise InvalidStorageKeyError(f"storage key contains an unsafe segment: {key!r}")
    return key


@dataclass(frozen=True, slots=True)
class ObjectInfo:
    key: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class PresignedUpload:
    url: str
    method: str
    headers: dict[str, str]
    expires_in: int


class Storage(ABC):
    supports_presigned_upload: bool = False
    supports_presigned_download: bool = False

    @abstractmethod
    async def save(self, key: str, data: bytes | Path) -> int: ...

    @abstractmethod
    async def download_to(self, key: str, destination: Path) -> int: ...

    @abstractmethod
    def stream(self, key: str, chunk_size: int = STREAM_CHUNK_BYTES) -> AsyncIterator[bytes]: ...

    @abstractmethod
    async def head(self, key: str) -> ObjectInfo | None: ...

    @abstractmethod
    async def delete(self, key: str) -> bool: ...

    @abstractmethod
    def local_path(self, key: str) -> Path | None: ...

    async def exists(self, key: str) -> bool:
        return await self.head(key) is not None

    async def presign_upload(self, key: str, *, content_length: int) -> PresignedUpload | None:
        return None

    async def presign_download(
        self, key: str, *, content_type: str, content_disposition: str
    ) -> str | None:
        return None
