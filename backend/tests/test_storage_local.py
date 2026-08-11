import uuid
from pathlib import Path

import pytest

from app.storage import LocalStorage, output_key, source_key, upload_key
from app.storage.base import (
    InvalidStorageKeyError,
    StorageObjectNotFoundError,
    validate_storage_key,
)

WORKSPACE_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")
JOB_ID = uuid.UUID("22222222-2222-2222-2222-222222222222")


async def collect(storage: LocalStorage, key: str, chunk_size: int = 4) -> bytes:
    return b"".join([chunk async for chunk in storage.stream(key, chunk_size)])


def test_source_key_is_scoped_and_keeps_a_safe_extension() -> None:
    key = source_key(WORKSPACE_ID, "Holiday Clip.MP4")

    assert key.startswith(f"sources/{WORKSPACE_ID}/")
    assert key.endswith(".mp4")
    assert validate_storage_key(key) == key


def test_source_key_is_unique() -> None:
    keys = {source_key(WORKSPACE_ID, "a.mp3") for _ in range(50)}

    assert len(keys) == 50


def test_source_key_drops_unsafe_filenames() -> None:
    key = source_key(WORKSPACE_ID, "../../etc/passwd")

    assert ".." not in key
    assert key.count("/") == 2


def test_output_key_is_derived_from_the_job() -> None:
    assert output_key(WORKSPACE_ID, JOB_ID, "mp3") == f"outputs/{WORKSPACE_ID}/{JOB_ID}.mp3"


def test_upload_key_is_derived_from_the_reservation() -> None:
    assert upload_key(WORKSPACE_ID, JOB_ID, "clip.WAV") == f"uploads/{WORKSPACE_ID}/{JOB_ID}.wav"


async def test_save_head_stream_and_delete_round_trip(storage: LocalStorage) -> None:
    key = source_key(WORKSPACE_ID, "clip.wav")

    assert await storage.exists(key) is False
    assert await storage.save(key, b"media-bytes") == 11
    assert await storage.exists(key) is True
    info = await storage.head(key)
    assert info is not None and info.size_bytes == 11
    assert await collect(storage, key) == b"media-bytes"
    assert await storage.delete(key) is True
    assert await storage.delete(key) is False
    assert await storage.head(key) is None


async def test_save_streams_from_a_path(storage: LocalStorage, tmp_path: Path) -> None:
    source = tmp_path / "clip.wav"
    source.write_bytes(b"streamed")
    key = source_key(WORKSPACE_ID, "clip.wav")

    assert await storage.save(key, source) == 8
    assert await collect(storage, key) == b"streamed"


async def test_download_to_writes_a_local_file(storage: LocalStorage, tmp_path: Path) -> None:
    key = source_key(WORKSPACE_ID, "clip.wav")
    await storage.save(key, b"downloaded")
    destination = tmp_path / "scratch.wav"

    assert await storage.download_to(key, destination) == 10
    assert destination.read_bytes() == b"downloaded"


async def test_stream_yields_chunks_without_buffering_everything(storage: LocalStorage) -> None:
    key = source_key(WORKSPACE_ID, "clip.wav")
    await storage.save(key, b"0123456789")

    chunks = [chunk async for chunk in storage.stream(key, 4)]

    assert chunks == [b"0123", b"4567", b"89"]


async def test_save_creates_missing_directories(storage: LocalStorage) -> None:
    await storage.save("files/nested/deep/object.bin", b"x")

    assert (storage.root / "files" / "nested" / "deep" / "object.bin").is_file()


async def test_missing_objects_are_reported_and_raise_on_read(
    storage: LocalStorage, tmp_path: Path
) -> None:
    assert await storage.head("files/missing.bin") is None
    assert await storage.exists("files/missing.bin") is False
    with pytest.raises(StorageObjectNotFoundError):
        await collect(storage, "files/missing.bin")
    with pytest.raises(StorageObjectNotFoundError):
        await storage.download_to("files/missing.bin", tmp_path / "out.bin")


async def test_local_path_stays_inside_the_root(storage: LocalStorage) -> None:
    key = source_key(WORKSPACE_ID, "clip.mkv")
    await storage.save(key, b"x")

    path = storage.local_path(key)

    assert path is not None
    assert storage.root in path.parents


def test_local_path_is_none_for_missing_objects(storage: LocalStorage) -> None:
    assert storage.local_path("files/missing.bin") is None


@pytest.mark.parametrize(
    "key",
    [
        "",
        ".",
        "..",
        "../secrets.env",
        "files/../../secrets.env",
        "/etc/passwd",
        "files//double.bin",
        "files/./relative.bin",
        "files/trailing/",
        "files\\windows.bin",
        "..\\..\\windows.bin",
        "files/nul\x00.bin",
        ".hidden",
        "files/.hidden",
        "a" * 1025,
    ],
)
async def test_invalid_keys_are_rejected(storage: LocalStorage, key: str) -> None:
    with pytest.raises(InvalidStorageKeyError):
        await storage.save(key, b"x")
    with pytest.raises(InvalidStorageKeyError):
        await storage.head(key)
    with pytest.raises(InvalidStorageKeyError):
        await storage.delete(key)
    with pytest.raises(InvalidStorageKeyError):
        storage.local_path(key)


async def test_traversal_attempt_does_not_touch_the_filesystem(
    storage: LocalStorage, tmp_path: Path
) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text("original")

    with pytest.raises(InvalidStorageKeyError):
        await storage.save("../outside.txt", b"overwritten")

    assert outside.read_text() == "original"


async def test_symlinked_key_cannot_escape_the_root(storage: LocalStorage, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (storage.root / "escape").symlink_to(outside, target_is_directory=True)

    with pytest.raises(InvalidStorageKeyError):
        await storage.save("escape/object.bin", b"x")

    assert not (outside / "object.bin").exists()
