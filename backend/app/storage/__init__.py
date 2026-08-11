import logging
from functools import lru_cache

from app.core.config import Settings, get_settings
from app.storage.base import (
    STREAM_CHUNK_BYTES,
    InvalidStorageKeyError,
    ObjectInfo,
    PresignedUpload,
    Storage,
    StorageError,
    StorageObjectNotFoundError,
    validate_storage_key,
)
from app.storage.keys import output_key, source_key, upload_key
from app.storage.local import LocalStorage
from app.storage.scratch import ScratchCapacityError, ScratchSpace, scratch_from_settings

logger = logging.getLogger(__name__)


def build_storage(settings: Settings) -> Storage:
    if settings.storage_backend == "s3":
        from app.storage.s3 import S3Storage

        return S3Storage(
            bucket=settings.s3_bucket,
            region=settings.s3_region,
            endpoint_url=settings.s3_endpoint_url,
            public_endpoint_url=settings.s3_public_endpoint_url,
            access_key_id=settings.s3_access_key_id,
            secret_access_key=settings.s3_secret_access_key,
            use_path_style=settings.s3_use_path_style,
            presign_expiry_seconds=settings.s3_presign_expiry_seconds,
        )
    return LocalStorage(settings.storage_root)


@lru_cache
def get_storage() -> Storage:
    return build_storage(get_settings())


@lru_cache
def get_scratch() -> ScratchSpace:
    return scratch_from_settings(get_settings())


async def prepare_storage(storage: Storage, scratch: ScratchSpace) -> None:
    scratch.prepare()
    await scratch.cleanup_stale()
    if isinstance(storage, LocalStorage):
        storage.ensure_root()
        return
    ensure_bucket = getattr(storage, "ensure_bucket", None)
    if ensure_bucket is not None:
        await ensure_bucket()


__all__ = [
    "STREAM_CHUNK_BYTES",
    "InvalidStorageKeyError",
    "LocalStorage",
    "ObjectInfo",
    "PresignedUpload",
    "ScratchCapacityError",
    "ScratchSpace",
    "Storage",
    "StorageError",
    "StorageObjectNotFoundError",
    "build_storage",
    "get_scratch",
    "get_storage",
    "output_key",
    "prepare_storage",
    "source_key",
    "upload_key",
    "validate_storage_key",
]
