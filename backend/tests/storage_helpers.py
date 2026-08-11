from collections.abc import AsyncIterator
from pathlib import Path

from app.storage import ObjectInfo, PresignedUpload, Storage


class DelegatingStorage(Storage):
    def __init__(self, inner: Storage) -> None:
        self.inner = inner
        self.supports_presigned_upload = inner.supports_presigned_upload
        self.supports_presigned_download = inner.supports_presigned_download

    async def save(self, key: str, data: bytes | Path) -> int:
        return await self.inner.save(key, data)

    async def download_to(self, key: str, destination: Path) -> int:
        return await self.inner.download_to(key, destination)

    def stream(self, key: str, chunk_size: int = 1024 * 1024) -> AsyncIterator[bytes]:
        return self.inner.stream(key, chunk_size)

    async def head(self, key: str) -> ObjectInfo | None:
        return await self.inner.head(key)

    async def delete(self, key: str) -> bool:
        return await self.inner.delete(key)

    def local_path(self, key: str) -> Path | None:
        return self.inner.local_path(key)

    async def presign_upload(self, key: str, *, content_length: int) -> PresignedUpload | None:
        return await self.inner.presign_upload(key, content_length=content_length)

    async def presign_download(
        self, key: str, *, content_type: str, content_disposition: str
    ) -> str | None:
        return await self.inner.presign_download(
            key, content_type=content_type, content_disposition=content_disposition
        )


class RemoteLikeStorage(DelegatingStorage):
    def local_path(self, key: str) -> None:
        return None


class PresigningStorage(RemoteLikeStorage):
    supports_presigned_upload = True
    supports_presigned_download = True

    def __init__(self, inner: Storage) -> None:
        super().__init__(inner)
        self.supports_presigned_upload = True
        self.supports_presigned_download = True
        self.signed: list[tuple[str, str]] = []

    async def presign_upload(self, key: str, *, content_length: int) -> PresignedUpload:
        self.signed.append(("put", key))
        return PresignedUpload(
            url=f"https://s3.test/bucket/{key}",
            method="PUT",
            headers={"Content-Type": "application/octet-stream"},
            expires_in=900,
        )

    async def presign_download(
        self, key: str, *, content_type: str, content_disposition: str
    ) -> str:
        self.signed.append(("get", key))
        return f"https://s3.test/bucket/{key}?signed=1"
