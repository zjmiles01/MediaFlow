import asyncio
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from app.storage.base import (
    STREAM_CHUNK_BYTES,
    ObjectInfo,
    PresignedUpload,
    Storage,
    StorageError,
    StorageObjectNotFoundError,
    validate_storage_key,
)

logger = logging.getLogger(__name__)

MISSING_CODES = {"404", "NoSuchKey", "NotFound"}


def _is_missing(error: Exception) -> bool:
    response = getattr(error, "response", None) or {}
    return str(response.get("Error", {}).get("Code", "")) in MISSING_CODES


class S3Storage(Storage):
    supports_presigned_upload = True
    supports_presigned_download = True

    def __init__(
        self,
        *,
        bucket: str,
        region: str,
        endpoint_url: str | None = None,
        public_endpoint_url: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        use_path_style: bool = True,
        presign_expiry_seconds: int = 900,
        client: Any | None = None,
    ) -> None:
        self.bucket = bucket
        self.presign_expiry_seconds = presign_expiry_seconds
        self._client = client or _build_client(
            region=region,
            endpoint_url=endpoint_url,
            access_key_id=access_key_id,
            secret_access_key=secret_access_key,
            use_path_style=use_path_style,
        )
        # browsers reach object storage on a different host than the API does in some deployments
        self._presign_client = self._client
        if client is None and public_endpoint_url and public_endpoint_url != endpoint_url:
            self._presign_client = _build_client(
                region=region,
                endpoint_url=public_endpoint_url,
                access_key_id=access_key_id,
                secret_access_key=secret_access_key,
                use_path_style=use_path_style,
            )

    async def ensure_bucket(self) -> None:
        await asyncio.to_thread(self._ensure_bucket)

    async def save(self, key: str, data: bytes | Path) -> int:
        return await asyncio.to_thread(self._save, key, data)

    async def download_to(self, key: str, destination: Path) -> int:
        return await asyncio.to_thread(self._download_to, key, destination)

    async def stream(self, key: str, chunk_size: int = STREAM_CHUNK_BYTES) -> AsyncIterator[bytes]:
        body = await asyncio.to_thread(self._open_body, key)
        try:
            while chunk := await asyncio.to_thread(body.read, chunk_size):
                yield chunk
        finally:
            await asyncio.to_thread(body.close)

    async def head(self, key: str) -> ObjectInfo | None:
        return await asyncio.to_thread(self._head, key)

    async def delete(self, key: str) -> bool:
        return await asyncio.to_thread(self._delete, key)

    def local_path(self, key: str) -> Path | None:
        return None

    async def presign_upload(self, key: str, *, content_length: int) -> PresignedUpload | None:
        url = await asyncio.to_thread(
            self._presign, "put_object", {"Bucket": self.bucket, "Key": validate_storage_key(key)}
        )
        return PresignedUpload(
            url=url,
            method="PUT",
            headers={"Content-Type": "application/octet-stream"},
            expires_in=self.presign_expiry_seconds,
        )

    async def presign_download(
        self, key: str, *, content_type: str, content_disposition: str
    ) -> str | None:
        return await asyncio.to_thread(
            self._presign,
            "get_object",
            {
                "Bucket": self.bucket,
                "Key": validate_storage_key(key),
                "ResponseContentType": content_type,
                "ResponseContentDisposition": content_disposition,
            },
        )

    def _ensure_bucket(self) -> None:
        try:
            self._client.head_bucket(Bucket=self.bucket)
        except Exception as exc:
            if not _is_missing(exc):
                raise StorageError(f"bucket {self.bucket!r} is not reachable") from exc
            self._client.create_bucket(Bucket=self.bucket)
            logger.info("created bucket %s", self.bucket)

    def _save(self, key: str, data: bytes | Path) -> int:
        validated = validate_storage_key(key)
        try:
            if isinstance(data, bytes | bytearray):
                self._client.put_object(Bucket=self.bucket, Key=validated, Body=bytes(data))
                return len(data)
            self._client.upload_file(str(data), self.bucket, validated)
        except Exception as exc:
            raise StorageError(f"could not store object {key!r}") from exc
        return Path(data).stat().st_size

    def _download_to(self, key: str, destination: Path) -> int:
        validated = validate_storage_key(key)
        try:
            self._client.download_file(self.bucket, validated, str(destination))
        except Exception as exc:
            if _is_missing(exc):
                raise StorageObjectNotFoundError(f"no stored object for key {key!r}") from exc
            raise StorageError(f"could not read object {key!r}") from exc
        return destination.stat().st_size

    def _open_body(self, key: str) -> Any:
        try:
            response = self._client.get_object(Bucket=self.bucket, Key=validate_storage_key(key))
        except Exception as exc:
            if _is_missing(exc):
                raise StorageObjectNotFoundError(f"no stored object for key {key!r}") from exc
            raise StorageError(f"could not read object {key!r}") from exc
        return response["Body"]

    def _head(self, key: str) -> ObjectInfo | None:
        validated = validate_storage_key(key)
        try:
            response = self._client.head_object(Bucket=self.bucket, Key=validated)
        except Exception as exc:
            if _is_missing(exc):
                return None
            raise StorageError(f"could not inspect object {key!r}") from exc
        return ObjectInfo(key=validated, size_bytes=int(response["ContentLength"]))

    def _delete(self, key: str) -> bool:
        if self._head(key) is None:
            return False
        try:
            self._client.delete_object(Bucket=self.bucket, Key=validate_storage_key(key))
        except Exception as exc:
            raise StorageError(f"could not delete object {key!r}") from exc
        return True

    def _presign(self, operation: str, params: dict[str, Any]) -> str:
        try:
            return self._presign_client.generate_presigned_url(
                operation, Params=params, ExpiresIn=self.presign_expiry_seconds
            )
        except Exception as exc:
            raise StorageError(f"could not sign a URL for {params.get('Key')!r}") from exc


def _build_client(
    *,
    region: str,
    endpoint_url: str | None,
    access_key_id: str | None,
    secret_access_key: str | None,
    use_path_style: bool,
) -> Any:
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        region_name=region,
        endpoint_url=endpoint_url,
        aws_access_key_id=access_key_id,
        aws_secret_access_key=secret_access_key,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path" if use_path_style else "virtual"},
            retries={"max_attempts": 3, "mode": "standard"},
        ),
    )
