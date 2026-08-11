import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import worker as worker_module
from app.converters import media as media_converter
from app.core.config import Settings
from app.media.ffmpeg import ConversionCancelledError
from app.media.identify import SourceIdentity
from app.media.registry import INPUT_FORMATS
from app.models import (
    ConversionJob,
    ConversionOutput,
    ConversionStatus,
    MediaFile,
    MediaFileStatus,
    MediaType,
    Workspace,
    WorkspaceType,
)
from app.storage import LocalStorage, ScratchSpace, output_key, source_key
from app.storage.scratch import ScratchCapacityError
from app.worker import ConversionWorker
from tests.storage_helpers import RemoteLikeStorage

SOURCE_BYTES = b"source-media" * 512


class CountingRemoteStorage(RemoteLikeStorage):
    def __init__(self, inner) -> None:
        super().__init__(inner)
        self.downloads: list[str] = []
        self.uploads: list[str] = []

    async def download_to(self, key: str, destination: Path) -> int:
        self.downloads.append(key)
        return await self.inner.download_to(key, destination)

    async def save(self, key: str, data: bytes | Path) -> int:
        if isinstance(data, Path):
            self.uploads.append(key)
        return await self.inner.save(key, data)


async def make_job(session: AsyncSession, storage: LocalStorage) -> ConversionJob:
    workspace = Workspace(
        name="Queue",
        workspace_type=WorkspaceType.QUICK,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    session.add(workspace)
    await session.flush()
    key = source_key(workspace.id, "tone.wav")
    await storage.save(key, SOURCE_BYTES)
    source = MediaFile(
        workspace_id=workspace.id,
        original_name="tone.wav",
        display_name="tone.wav",
        storage_key=key,
        media_type=MediaType.AUDIO,
        detected_format="wav",
        size_bytes=len(SOURCE_BYTES),
        status=MediaFileStatus.READY,
        expires_at=workspace.expires_at,
    )
    session.add(source)
    await session.flush()
    job = ConversionJob(workspace_id=workspace.id, source_file_id=source.id, target_format="mp3")
    session.add(job)
    await session.commit()
    return job


def scratch_entries(scratch: ScratchSpace) -> list[Path]:
    return list(scratch.root.iterdir()) if scratch.root.is_dir() else []


def install_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_probe(*args, **kwargs):
        return SourceIdentity(INPUT_FORMATS["wav"], MediaType.AUDIO, 10.0)

    monkeypatch.setattr(worker_module, "identify_source", fake_probe)


async def run_worker(factory, storage, settings: Settings, scratch: ScratchSpace) -> None:
    await ConversionWorker(factory, storage, settings, worker_id="worker-a", scratch=scratch).run(
        once=True
    )


async def test_remote_source_is_streamed_to_scratch_and_output_uploaded_from_scratch(
    db_session: AsyncSession,
    storage: LocalStorage,
    scratch: ScratchSpace,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job = await make_job(db_session, storage)
    remote = CountingRemoteStorage(storage)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    seen: list[bytes] = []
    install_probe(monkeypatch)

    async def fake_convert(settings, source, target, output, **kwargs):
        seen.append(source.read_bytes())
        assert scratch.root in source.parents
        target.write_bytes(b"converted")

    monkeypatch.setattr(media_converter, "convert_media_with_progress", fake_convert)

    await run_worker(factory, remote, settings, scratch)

    async with factory() as session:
        current = await session.get(ConversionJob, job.id)
        outputs = list(await session.scalars(select(ConversionOutput)))
    assert seen == [SOURCE_BYTES]
    assert remote.downloads == [(await _source_key(factory, job.id))]
    assert remote.uploads == [output_key(current.workspace_id, job.id, "mp3")]
    assert current.status is ConversionStatus.COMPLETED
    assert len(outputs) == 1
    assert scratch_entries(scratch) == []


async def test_local_storage_skips_the_scratch_copy(
    db_session: AsyncSession,
    storage: LocalStorage,
    scratch: ScratchSpace,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await make_job(db_session, storage)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    install_probe(monkeypatch)
    roots: list[Path] = []

    async def fake_convert(settings, source, target, output, **kwargs):
        roots.append(source)
        target.write_bytes(b"converted")

    monkeypatch.setattr(media_converter, "convert_media_with_progress", fake_convert)

    await run_worker(factory, storage, settings, scratch)

    assert storage.root in roots[0].parents
    assert scratch_entries(scratch) == []


async def test_scratch_is_cleared_after_a_conversion_failure(
    db_session: AsyncSession,
    storage: LocalStorage,
    scratch: ScratchSpace,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job = await make_job(db_session, storage)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    install_probe(monkeypatch)

    async def failing_convert(settings, source, target, output, **kwargs):
        raise RuntimeError("ffmpeg exploded")

    monkeypatch.setattr(media_converter, "convert_media_with_progress", failing_convert)

    await run_worker(factory, CountingRemoteStorage(storage), settings, scratch)

    async with factory() as session:
        current = await session.get(ConversionJob, job.id)
    assert current.status is ConversionStatus.FAILED
    assert scratch_entries(scratch) == []


async def test_scratch_and_partial_output_are_cleared_after_cancellation(
    db_session: AsyncSession,
    storage: LocalStorage,
    scratch: ScratchSpace,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.job_queue import request_cancellation

    job = await make_job(db_session, storage)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    remote = CountingRemoteStorage(storage)
    install_probe(monkeypatch)
    started = asyncio.Event()

    async def slow_convert(settings, source, target, output, *, is_cancel_requested, **kwargs):
        target.write_bytes(b"partial")
        started.set()
        while not await is_cancel_requested():
            await asyncio.sleep(0.02)
        raise ConversionCancelledError

    monkeypatch.setattr(media_converter, "convert_media_with_progress", slow_convert)
    task = asyncio.create_task(run_worker(factory, remote, settings, scratch))
    await started.wait()
    async with factory() as session:
        await request_cancellation(session, await session.get(ConversionJob, job.id))
    await task

    async with factory() as session:
        current = await session.get(ConversionJob, job.id)
    assert current.status is ConversionStatus.CANCELLED
    assert await remote.head(output_key(current.workspace_id, job.id, "mp3")) is None
    assert scratch_entries(scratch) == []


async def test_scratch_is_cleared_when_a_transient_failure_schedules_a_retry(
    db_session: AsyncSession,
    storage: LocalStorage,
    scratch: ScratchSpace,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job = await make_job(db_session, storage)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    install_probe(monkeypatch)

    class FailingUploadStorage(CountingRemoteStorage):
        async def save(self, key: str, data):
            if key.startswith("outputs/"):
                raise OSError("temporarily unavailable")
            return await super().save(key, data)

    async def fake_convert(settings, source, target, output, **kwargs):
        target.write_bytes(b"converted")

    monkeypatch.setattr(media_converter, "convert_media_with_progress", fake_convert)

    await run_worker(factory, FailingUploadStorage(storage), settings, scratch)

    async with factory() as session:
        current = await session.get(ConversionJob, job.id)
    assert current.status is ConversionStatus.PENDING
    assert current.progress_stage == "retrying"
    assert scratch_entries(scratch) == []


async def test_a_source_larger_than_the_scratch_limit_is_not_materialized(
    db_session: AsyncSession,
    storage: LocalStorage,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job = await make_job(db_session, storage)
    tiny_scratch = ScratchSpace(tmp_path / "tiny-scratch", max_bytes=16)
    remote = CountingRemoteStorage(storage)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    install_probe(monkeypatch)

    with pytest.raises(ScratchCapacityError):
        await tiny_scratch.ensure_capacity(len(SOURCE_BYTES) * 2)

    await run_worker(factory, remote, settings, tiny_scratch)

    async with factory() as session:
        current = await session.get(ConversionJob, job.id)
    assert remote.downloads == []
    assert current.status is not ConversionStatus.COMPLETED


async def _source_key(factory, job_id) -> str:
    async with factory() as session:
        job = await session.get(ConversionJob, job_id)
        source = await session.get(MediaFile, job.source_file_id)
    return source.storage_key
