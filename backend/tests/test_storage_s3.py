import os
import uuid
from pathlib import Path

import pytest

from app.storage import StorageObjectNotFoundError, source_key
from app.storage.base import InvalidStorageKeyError
from app.storage.s3 import S3Storage
from tests.fake_s3 import FakeS3Client

WORKSPACE_ID = uuid.UUID("33333333-3333-3333-3333-333333333333")
MINIO_ENDPOINT = os.environ.get("S3_TEST_ENDPOINT_URL")

requires_minio = pytest.mark.skipif(
    MINIO_ENDPOINT is None, reason="set S3_TEST_ENDPOINT_URL to run S3 integration tests"
)


@pytest.fixture
def client() -> FakeS3Client:
    fake = FakeS3Client()
    fake.create_bucket(Bucket="mediaflow")
    return fake


@pytest.fixture
def s3(client: FakeS3Client) -> S3Storage:
    return S3Storage(
        bucket="mediaflow", region="us-east-1", presign_expiry_seconds=120, client=client
    )


async def collect(storage: S3Storage, key: str, chunk_size: int = 4) -> bytes:
    return b"".join([chunk async for chunk in storage.stream(key, chunk_size)])


async def test_save_head_stream_and_delete_round_trip(s3: S3Storage) -> None:
    key = source_key(WORKSPACE_ID, "clip.wav")

    assert await s3.exists(key) is False
    assert await s3.save(key, b"media-bytes") == 11
    info = await s3.head(key)
    assert info is not None and info.size_bytes == 11
    assert await collect(s3, key) == b"media-bytes"
    assert await s3.delete(key) is True
    assert await s3.delete(key) is False


async def test_save_uploads_a_file_without_reading_it_into_memory(
    s3: S3Storage, client: FakeS3Client, tmp_path: Path
) -> None:
    source = tmp_path / "clip.wav"
    source.write_bytes(b"x" * 4096)
    key = source_key(WORKSPACE_ID, "clip.wav")

    assert await s3.save(key, source) == 4096
    assert client.objects[key] == b"x" * 4096


async def test_download_to_streams_into_scratch(s3: S3Storage, tmp_path: Path) -> None:
    key = source_key(WORKSPACE_ID, "clip.wav")
    await s3.save(key, b"downloaded")
    destination = tmp_path / "scratch.wav"

    assert await s3.download_to(key, destination) == 10
    assert destination.read_bytes() == b"downloaded"


async def test_stream_reads_in_bounded_chunks(s3: S3Storage, client: FakeS3Client) -> None:
    key = source_key(WORKSPACE_ID, "clip.wav")
    await s3.save(key, b"0123456789")

    chunks = [chunk async for chunk in s3.stream(key, 4)]

    assert chunks == [b"0123", b"4567", b"89"]
    assert max(client.reads) <= 4


async def test_missing_objects_are_reported_and_raise_on_read(
    s3: S3Storage, tmp_path: Path
) -> None:
    assert await s3.head("sources/missing.bin") is None
    assert await s3.exists("sources/missing.bin") is False
    assert s3.local_path("sources/missing.bin") is None
    with pytest.raises(StorageObjectNotFoundError):
        await collect(s3, "sources/missing.bin")
    with pytest.raises(StorageObjectNotFoundError):
        await s3.download_to("sources/missing.bin", tmp_path / "out.bin")


async def test_presigned_upload_targets_the_generated_key(
    s3: S3Storage, client: FakeS3Client
) -> None:
    key = source_key(WORKSPACE_ID, "clip.wav")

    instructions = await s3.presign_upload(key, content_length=10)

    assert instructions is not None
    assert instructions.method == "PUT"
    assert instructions.expires_in == 120
    operation, params, expires = client.signed[0]
    assert operation == "put_object"
    assert params["Key"] == key
    assert expires == 120


async def test_presigned_download_carries_disposition_and_expiry(
    s3: S3Storage, client: FakeS3Client
) -> None:
    key = source_key(WORKSPACE_ID, "clip.wav")

    url = await s3.presign_download(
        key, content_type="audio/mpeg", content_disposition='attachment; filename="tone.mp3"'
    )

    assert url is not None and "expires=120" in url
    operation, params, _ = client.signed[0]
    assert operation == "get_object"
    assert params["ResponseContentType"] == "audio/mpeg"
    assert "tone.mp3" in params["ResponseContentDisposition"]


async def test_invalid_keys_are_rejected_before_any_call(
    s3: S3Storage, client: FakeS3Client
) -> None:
    for key in ("../secrets.env", "/etc/passwd", "files\\windows.bin"):
        with pytest.raises(InvalidStorageKeyError):
            await s3.save(key, b"x")
        with pytest.raises(InvalidStorageKeyError):
            await s3.head(key)
    assert client.objects == {}


async def test_ensure_bucket_creates_a_missing_bucket(client: FakeS3Client) -> None:
    storage = S3Storage(bucket="fresh", region="us-east-1", client=client)

    await storage.ensure_bucket()

    assert "fresh" in client.buckets


@requires_minio
async def test_minio_round_trip(tmp_path: Path) -> None:
    storage = S3Storage(
        bucket=os.environ.get("S3_TEST_BUCKET", "mediaflow-test"),
        region=os.environ.get("S3_TEST_REGION", "us-east-1"),
        endpoint_url=MINIO_ENDPOINT,
        access_key_id=os.environ.get("S3_TEST_ACCESS_KEY_ID"),
        secret_access_key=os.environ.get("S3_TEST_SECRET_ACCESS_KEY"),
    )
    await storage.ensure_bucket()
    key = source_key(WORKSPACE_ID, "clip.wav")
    payload = tmp_path / "clip.wav"
    payload.write_bytes(b"y" * 5000)

    try:
        assert await storage.save(key, payload) == 5000
        info = await storage.head(key)
        assert info is not None and info.size_bytes == 5000
        assert await collect(storage, key, 1024) == b"y" * 5000
        assert await storage.presign_upload(key, content_length=5000) is not None
    finally:
        await storage.delete(key)
