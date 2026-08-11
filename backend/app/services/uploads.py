import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import Request

from app.core.errors import EmptyUploadError, FileTooLargeError
from app.storage import ScratchSpace

UPLOAD_CHUNK_BYTES = 1024 * 1024

ChunkReader = Callable[[int], Awaitable[bytes]]


@dataclass(frozen=True, slots=True)
class StagedUpload:
    path: Path
    original_name: str
    size_bytes: int


def enforce_content_length(request: Request, max_bytes: int) -> None:
    header = request.headers.get("content-length")
    if header is None:
        return
    try:
        declared = int(header)
    except ValueError:
        return
    if declared > max_bytes:
        raise FileTooLargeError(f"The upload is larger than the {max_bytes} byte limit.")


@asynccontextmanager
async def staged_upload(
    read: ChunkReader, original_name: str, *, max_bytes: int, scratch: ScratchSpace
) -> AsyncIterator[StagedUpload]:
    async with scratch.file(Path(original_name).suffix) as path:
        size = await _write_chunks(read, path, max_bytes)
        if size == 0:
            raise EmptyUploadError
        yield StagedUpload(path=path, original_name=original_name, size_bytes=size)


async def _write_chunks(read: ChunkReader, path: Path, max_bytes: int) -> int:
    size = 0
    with path.open("wb") as handle:
        while chunk := await read(UPLOAD_CHUNK_BYTES):
            size += len(chunk)
            if size > max_bytes:
                raise FileTooLargeError(f"The file is larger than the {max_bytes} byte limit.")
            await asyncio.to_thread(handle.write, chunk)
    return size
