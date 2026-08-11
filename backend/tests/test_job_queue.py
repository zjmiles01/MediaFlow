import asyncio
from datetime import UTC, datetime, timedelta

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
from app.models.mixins import as_utc
from app.services.job_queue import (
    claim_next_job,
    ensure_job_transition,
    fail_or_retry_job,
    request_cancellation,
)
from app.storage import LocalStorage, StorageError, source_key
from app.worker import ConversionWorker


async def make_jobs(
    session: AsyncSession,
    storage: LocalStorage,
    count: int = 1,
    *,
    next_attempt_at: datetime | None = None,
) -> list[ConversionJob]:
    workspace = Workspace(
        name="Queue",
        workspace_type=WorkspaceType.QUICK,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    session.add(workspace)
    await session.flush()
    jobs = []
    for index in range(count):
        key = source_key(workspace.id, f"tone-{index}.wav")
        await storage.save(key, b"source")
        source = MediaFile(
            workspace_id=workspace.id,
            original_name=f"tone-{index}.wav",
            display_name=f"tone-{index}.wav",
            storage_key=key,
            media_type=MediaType.AUDIO,
            detected_format="wav",
            size_bytes=6,
            status=MediaFileStatus.READY,
            expires_at=workspace.expires_at,
        )
        session.add(source)
        await session.flush()
        job = ConversionJob(
            workspace_id=workspace.id,
            source_file_id=source.id,
            target_format="mp3",
            queued_at=datetime.now(UTC) + timedelta(milliseconds=index),
            next_attempt_at=next_attempt_at,
        )
        session.add(job)
        jobs.append(job)
    await session.commit()
    return jobs


async def test_claim_is_atomic_and_ordered(
    db_session: AsyncSession, storage: LocalStorage, settings: Settings
) -> None:
    jobs = await make_jobs(db_session, storage, 2)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)

    async with factory() as first_session:
        first = await claim_next_job(first_session, "worker-a", settings)
    async with factory() as second_session:
        second = await claim_next_job(second_session, "worker-b", settings)
    async with factory() as third_session:
        third = await claim_next_job(third_session, "worker-c", settings)

    assert first is not None and first.id == jobs[0].id
    assert second is not None and second.id == jobs[1].id
    assert first.id != second.id
    assert third is None
    assert first.attempt_count == second.attempt_count == 1


async def test_future_retry_is_not_claimed(
    db_session: AsyncSession, storage: LocalStorage, settings: Settings
) -> None:
    await make_jobs(db_session, storage, next_attempt_at=datetime.now(UTC) + timedelta(minutes=5))
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)

    async with factory() as session:
        claimed = await claim_next_job(session, "worker-a", settings)

    assert claimed is None


async def test_pending_cancellation_is_immediate_and_idempotent(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    [job] = await make_jobs(db_session, storage)

    await request_cancellation(db_session, job)
    first_completed_at = as_utc(job.completed_at)
    await request_cancellation(db_session, job)

    assert job.status is ConversionStatus.CANCELLED
    assert job.progress_stage == "cancelled"
    assert as_utc(job.completed_at) == first_completed_at


async def test_completed_job_cancellation_is_stable(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    [job] = await make_jobs(db_session, storage)
    job.status = ConversionStatus.COMPLETED
    job.completed_at = datetime.now(UTC)
    job.progress_stage = "completed"
    job.progress_percent = 100
    await db_session.commit()

    await request_cancellation(db_session, job)

    assert job.status is ConversionStatus.COMPLETED
    assert job.cancel_requested_at is None


async def test_terminal_job_cannot_transition_back_to_processing(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    [job] = await make_jobs(db_session, storage)
    job.status = ConversionStatus.FAILED
    job.completed_at = datetime.now(UTC)
    job.error_message = "failed"

    with pytest.raises(ValueError, match="invalid conversion transition"):
        ensure_job_transition(job, ConversionStatus.PROCESSING)


async def test_cancel_requested_job_never_retries_after_transient_failure(
    db_session: AsyncSession, storage: LocalStorage, settings: Settings
) -> None:
    [job] = await make_jobs(db_session, storage)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    async with factory() as session:
        claimed = await claim_next_job(session, "worker-a", settings)
    async with factory() as session:
        current = await session.get(ConversionJob, job.id)
        await request_cancellation(session, current)

    await fail_or_retry_job(
        factory,
        claimed.id,
        "worker-a",
        settings,
        message="failed",
        failure_code="temporary",
        retryable=True,
    )

    async with factory() as session:
        current = await session.get(ConversionJob, job.id)
    assert current.status is ConversionStatus.CANCELLED
    assert current.next_attempt_at is None


async def test_worker_persists_progress_and_one_output(
    db_session: AsyncSession,
    storage: LocalStorage,
    settings: Settings,
    monkeypatch,
) -> None:
    [job] = await make_jobs(db_session, storage)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    observed: list[float | None] = []

    async def fake_probe(*args, **kwargs):
        return SourceIdentity(INPUT_FORMATS["wav"], MediaType.AUDIO, 10.0)

    async def fake_convert(settings, source, target, output, *, on_progress, **kwargs):
        target.write_bytes(b"converted")
        await on_progress(37.0)
        async with factory() as session:
            current = await session.get(ConversionJob, job.id)
            observed.append(current.progress_percent)

    monkeypatch.setattr(worker_module, "identify_source", fake_probe)
    monkeypatch.setattr(media_converter, "convert_media_with_progress", fake_convert)

    await ConversionWorker(factory, storage, settings, worker_id="worker-a").run(once=True)

    async with factory() as session:
        current = await session.get(ConversionJob, job.id)
        outputs = list(
            await session.scalars(
                select(ConversionOutput).where(ConversionOutput.conversion_job_id == job.id)
            )
        )
    assert observed == [37.0]
    assert current.status is ConversionStatus.COMPLETED
    assert current.progress_percent == 100
    assert len(outputs) == 1


async def test_processing_cancellation_stops_worker_and_removes_partial_output(
    db_session: AsyncSession,
    storage: LocalStorage,
    settings: Settings,
    monkeypatch,
) -> None:
    [job] = await make_jobs(db_session, storage)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    started = asyncio.Event()

    async def fake_probe(*args, **kwargs):
        return SourceIdentity(INPUT_FORMATS["wav"], MediaType.AUDIO, 10.0)

    async def slow_convert(settings, source, target, output, *, is_cancel_requested, **kwargs):
        target.write_bytes(b"partial")
        started.set()
        while not await is_cancel_requested():
            await asyncio.sleep(0.02)
        raise ConversionCancelledError

    monkeypatch.setattr(worker_module, "identify_source", fake_probe)
    monkeypatch.setattr(media_converter, "convert_media_with_progress", slow_convert)
    worker_task = asyncio.create_task(
        ConversionWorker(factory, storage, settings, worker_id="worker-a").run(once=True)
    )
    await started.wait()
    async with factory() as session:
        current = await session.get(ConversionJob, job.id)
        await request_cancellation(session, current)
    await worker_task

    async with factory() as session:
        current = await session.get(ConversionJob, job.id)
        output_count = len(list(await session.scalars(select(ConversionOutput))))
    assert current.status is ConversionStatus.CANCELLED
    assert output_count == 0
    assert not (storage.root / "outputs").exists()


async def test_transient_storage_failure_schedules_retry(
    db_session: AsyncSession,
    storage: LocalStorage,
    settings: Settings,
    monkeypatch,
) -> None:
    [job] = await make_jobs(db_session, storage)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)

    async def fake_probe(*args, **kwargs):
        return SourceIdentity(INPUT_FORMATS["wav"], MediaType.AUDIO, 10.0)

    async def fake_convert(settings, source, target, output, **kwargs):
        target.write_bytes(b"converted")

    original_save = storage.save

    async def fail_output_save(key, data):
        if key.startswith("outputs/"):
            raise StorageError("temporarily unavailable")
        return await original_save(key, data)

    monkeypatch.setattr(worker_module, "identify_source", fake_probe)
    monkeypatch.setattr(media_converter, "convert_media_with_progress", fake_convert)
    monkeypatch.setattr(storage, "save", fail_output_save)

    await ConversionWorker(factory, storage, settings, worker_id="worker-a").run(once=True)

    async with factory() as session:
        current = await session.get(ConversionJob, job.id)
    assert current.status is ConversionStatus.PENDING
    assert current.progress_stage == "retrying"
    assert current.attempt_count == 1
    assert current.next_attempt_at is not None
    assert current.failure_code == "transient_infrastructure"
