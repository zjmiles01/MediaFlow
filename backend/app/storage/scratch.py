import asyncio
import logging
import shutil
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from app.core.config import Settings
from app.storage.base import SAFE_EXTENSION, StorageError

logger = logging.getLogger(__name__)

STALE_SCRATCH_SECONDS = 6 * 60 * 60


class ScratchCapacityError(StorageError):
    pass


class ScratchSpace:
    def __init__(self, root: Path | str, max_bytes: int = 0) -> None:
        self._root = Path(root).expanduser().resolve()
        self._max_bytes = max_bytes

    @property
    def root(self) -> Path:
        return self._root

    def prepare(self) -> None:
        self._root.mkdir(parents=True, exist_ok=True)

    @asynccontextmanager
    async def directory(self) -> AsyncIterator[Path]:
        path = self._root / uuid.uuid4().hex
        await asyncio.to_thread(path.mkdir, parents=True)
        try:
            yield path
        finally:
            await asyncio.to_thread(shutil.rmtree, path, True)

    @asynccontextmanager
    async def file(self, suffix: str = "") -> AsyncIterator[Path]:
        async with self.directory() as directory:
            yield directory / f"{uuid.uuid4().hex}{_safe_suffix(suffix)}"

    async def ensure_capacity(self, needed_bytes: int) -> None:
        await asyncio.to_thread(self._ensure_capacity, needed_bytes)

    async def cleanup_stale(self, older_than_seconds: float = STALE_SCRATCH_SECONDS) -> int:
        return await asyncio.to_thread(self._cleanup_stale, older_than_seconds)

    def _ensure_capacity(self, needed_bytes: int) -> None:
        if needed_bytes <= 0:
            return
        if 0 < self._max_bytes < needed_bytes:
            raise ScratchCapacityError("the file is larger than the configured scratch limit")
        self._root.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self._root).free < needed_bytes:
            raise ScratchCapacityError("not enough scratch disk space is available")

    def _cleanup_stale(self, older_than_seconds: float) -> int:
        if not self._root.is_dir():
            return 0
        cutoff = time.time() - older_than_seconds
        removed = 0
        for entry in self._root.iterdir():
            try:
                if entry.stat().st_mtime > cutoff:
                    continue
                shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
                removed += 1
            except OSError:
                logger.warning("could not remove stale scratch entry %s", entry.name)
        return removed


def _safe_suffix(suffix: str) -> str:
    lowered = suffix.lower()
    return lowered if SAFE_EXTENSION.match(lowered) else ""


def scratch_from_settings(settings: Settings) -> ScratchSpace:
    return ScratchSpace(settings.local_scratch_root, settings.local_scratch_max_bytes)
