import asyncio
import logging
import os
import signal
import socket
import time
import uuid
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.converters import ConversionContext, get_converter
from app.core.config import Settings
from app.core.errors import ConversionFailedError, MediaFlowError
from app.media.ffmpeg import ConversionCancelledError
from app.media.filenames import build_output_filename
from app.media.identify import identify_source
from app.media.registry import OutputFormat, get_output_format, resolve_conversion
from app.models import (
    ConversionJob,
    ConversionOutput,
    ConversionStatus,
    MediaFile,
    Workspace,
)
from app.services.cleanup import acquire_cleanup_lock, cleanup_expired, release_cleanup_lock
from app.services.job_queue import (
    claim_next_job,
    ensure_job_transition,
    fail_or_retry_job,
    mark_cancelled,
    release_interrupted_job,
)
from app.services.media_files import build_output_file
from app.services.quotas import ensure_room, lock_workspace
from app.storage import ScratchSpace, Storage, StorageError, output_key
from app.storage.base import SAFE_EXTENSION
from app.storage.scratch import scratch_from_settings

logger = logging.getLogger(__name__)


class JobReporter:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        job_id: uuid.UUID,
        worker_id: str,
    ) -> None:
        self.factory = factory
        self.settings = settings
        self.job_id = job_id
        self.worker_id = worker_id
        self.cancel_requested = asyncio.Event()
        self._stopped = asyncio.Event()
        self._last_progress_at = 0.0
        self._last_percent: float | None = None
        self._monitor_error: BaseException | None = None

    async def monitor(self) -> None:
        last_heartbeat = 0.0
        try:
            while not self._stopped.is_set():
                now = time.monotonic()
                write_heartbeat = (
                    now - last_heartbeat >= self.settings.job_heartbeat_interval_seconds
                )
                async with self.factory() as session:
                    job = await session.scalar(
                        select(ConversionJob).where(
                            ConversionJob.id == self.job_id,
                            ConversionJob.status == ConversionStatus.PROCESSING,
                            ConversionJob.worker_id == self.worker_id,
                        )
                    )
                    if job is None:
                        self.cancel_requested.set()
                        return
                    if job.cancel_requested_at is not None:
                        self.cancel_requested.set()
                    if write_heartbeat:
                        job.heartbeat_at = _now()
                        await session.commit()
                        last_heartbeat = now
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._stopped.wait(), timeout=0.5)
        except (OSError, SQLAlchemyError) as exc:
            self._monitor_error = exc
            self.cancel_requested.set()

    async def stage(self, value: str, percent: float | None = None) -> None:
        await self._write(stage=value, percent=percent)

    async def progress(self, percent: float | None) -> None:
        now = time.monotonic()
        meaningful = percent is not None and (
            self._last_percent is None or percent - self._last_percent >= 1.0
        )
        if (
            not meaningful
            and now - self._last_progress_at < self.settings.progress_update_interval_seconds
        ):
            return
        await self._write(stage="converting", percent=percent)
        self._last_progress_at = now
        self._last_percent = percent

    async def is_cancel_requested(self) -> bool:
        if self._monitor_error is not None:
            raise self._monitor_error
        return self.cancel_requested.is_set()

    def stop(self) -> None:
        self._stopped.set()

    async def _write(self, *, stage: str, percent: float | None) -> None:
        async with self.factory() as session:
            job = await session.scalar(
                select(ConversionJob).where(
                    ConversionJob.id == self.job_id,
                    ConversionJob.status == ConversionStatus.PROCESSING,
                    ConversionJob.worker_id == self.worker_id,
                )
            )
            if job is None:
                self.cancel_requested.set()
                return
            if job.cancel_requested_at is not None:
                self.cancel_requested.set()
            job.progress_stage = stage
            job.progress_percent = percent
            job.heartbeat_at = _now()
            await session.commit()


class ConversionWorker:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        storage: Storage,
        settings: Settings,
        *,
        worker_id: str | None = None,
        scratch: ScratchSpace | None = None,
    ) -> None:
        self.factory = factory
        self.storage = storage
        self.settings = settings
        self.scratch = scratch or scratch_from_settings(settings)
        suffix = f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
        self.worker_id = worker_id or f"{settings.worker_id_prefix}-{suffix}"
        self.stop_requested = asyncio.Event()
        self.tasks: set[asyncio.Task[None]] = set()
        self._next_reclaim = 0.0

    async def run(self, *, once: bool = False) -> None:
        logger.info(
            "worker_started worker_id=%s concurrency=%s",
            self.worker_id,
            self.settings.worker_concurrency,
        )
        while not self.stop_requested.is_set():
            await self.reclaim()
            self.tasks = {task for task in self.tasks if not task.done()}
            claimed = False
            while (
                len(self.tasks) < self.settings.worker_concurrency
                and not self.stop_requested.is_set()
            ):
                async with self.factory() as session:
                    job = await claim_next_job(session, self.worker_id, self.settings)
                if job is None:
                    break
                claimed = True
                task = asyncio.create_task(self.execute(job.id), name=f"conversion-{job.id}")
                self.tasks.add(task)
            if once and not claimed and not self.tasks:
                break
            with suppress(TimeoutError):
                await asyncio.wait_for(
                    self.stop_requested.wait(), timeout=self.settings.worker_poll_interval_seconds
                )
        await self._finish_active_tasks()
        logger.info("worker_stopped worker_id=%s", self.worker_id)

    async def reclaim(self) -> None:
        """Reclaim expired workspaces, abandoned uploads and jobs orphaned by a crashed worker."""
        interval = self.settings.cleanup_interval_seconds
        if interval <= 0 or time.monotonic() < self._next_reclaim:
            return
        # sweeping no slower than the stale window bounds how long a crashed job stays claimed
        self._next_reclaim = time.monotonic() + min(
            interval, self.settings.stale_job_timeout_seconds
        )
        try:
            async with self.factory() as session:
                if not await acquire_cleanup_lock(session):
                    return
                try:
                    report = await cleanup_expired(
                        session,
                        self.storage,
                        stale_after=timedelta(seconds=self.settings.stale_job_timeout_seconds),
                        retry_delay=timedelta(seconds=self.settings.job_retry_delay_seconds),
                    )
                finally:
                    await release_cleanup_lock(session)
        except (OSError, StorageError, SQLAlchemyError):
            logger.exception("reclaim_failed worker_id=%s", self.worker_id)
            return
        if any(
            (
                report.workspaces_deleted,
                report.uploads_discarded,
                report.jobs_requeued,
                report.jobs_failed,
                report.jobs_cancelled,
            )
        ):
            logger.info(
                "reclaimed workspaces=%s files=%s uploads=%s jobs_requeued=%s jobs_failed=%s "
                "jobs_cancelled=%s",
                report.workspaces_deleted,
                report.files_deleted,
                report.uploads_discarded,
                report.jobs_requeued,
                report.jobs_failed,
                report.jobs_cancelled,
            )
        for failure in report.failures:
            logger.warning("reclaim_failure %s", failure)

    async def execute(self, job_id: uuid.UUID) -> None:
        logger.info("job_started job_id=%s worker_id=%s", job_id, self.worker_id)
        reporter = JobReporter(self.factory, self.settings, job_id, self.worker_id)
        monitor = asyncio.create_task(reporter.monitor())
        try:
            await self._execute(job_id, reporter)
            logger.info("job_completed job_id=%s worker_id=%s", job_id, self.worker_id)
        except ConversionCancelledError:
            await mark_cancelled(self.factory, job_id, self.worker_id)
            logger.info("job_cancelled job_id=%s worker_id=%s", job_id, self.worker_id)
        except asyncio.CancelledError:
            await release_interrupted_job(self.factory, job_id, self.worker_id, self.settings)
            logger.warning("job_interrupted job_id=%s worker_id=%s", job_id, self.worker_id)
        except (OSError, StorageError, SQLAlchemyError):
            logger.exception("job_transient_failure job_id=%s worker_id=%s", job_id, self.worker_id)
            await fail_or_retry_job(
                self.factory,
                job_id,
                self.worker_id,
                self.settings,
                message="The conversion could not be completed. Try again.",
                failure_code="transient_infrastructure",
                retryable=True,
            )
        except MediaFlowError as exc:
            startup_failure = bool(exc.detail and "executable not found" in exc.detail)
            logger.warning(
                "job_failed job_id=%s code=%s detail=%s", job_id, exc.code, exc.detail or ""
            )
            await fail_or_retry_job(
                self.factory,
                job_id,
                self.worker_id,
                self.settings,
                message=exc.message,
                failure_code=exc.code,
                retryable=startup_failure,
            )
        except Exception:
            logger.exception(
                "job_unexpected_failure job_id=%s worker_id=%s", job_id, self.worker_id
            )
            await fail_or_retry_job(
                self.factory,
                job_id,
                self.worker_id,
                self.settings,
                message=ConversionFailedError.message,
                failure_code="unexpected_failure",
                retryable=False,
            )
        finally:
            reporter.stop()
            await monitor

    async def _execute(self, job_id: uuid.UUID, reporter: JobReporter) -> None:
        async with self.factory() as session:
            job = await session.get(ConversionJob, job_id)
            if (
                job is None
                or job.status != ConversionStatus.PROCESSING
                or job.worker_id != self.worker_id
            ):
                return
            source = await session.get(MediaFile, job.source_file_id)
            if source is None:
                raise ConversionFailedError("The source file is no longer available.")
            target = get_output_format(job.target_format)
            workspace_id = job.workspace_id

        key = output_key(workspace_id, job_id, target.extension)
        try:
            async with self.scratch.directory() as work:
                source_path = self.storage.local_path(source.storage_key)
                if source_path is None:
                    await self.scratch.ensure_capacity(source.size_bytes * 2)
                    source_path = work / f"source{_safe_suffix(source.original_name)}"
                    await self.storage.download_to(source.storage_key, source_path)

                await reporter.stage("probing")
                identity = await identify_source(
                    self.settings, source_path, original_name=source.original_name
                )
                spec = resolve_conversion(identity.input_format.name, target.name)
                if await reporter.is_cancel_requested():
                    raise ConversionCancelledError

                output_path = work / f"output.{target.extension}"
                await reporter.stage("preparing")
                await get_converter(spec.engine)(
                    ConversionContext(
                        settings=self.settings,
                        spec=spec,
                        source=source_path,
                        target=output_path,
                        workdir=work,
                        duration_seconds=identity.duration_seconds,
                        on_progress=reporter.progress,
                        is_cancel_requested=reporter.is_cancel_requested,
                    )
                )
                if await reporter.is_cancel_requested():
                    raise ConversionCancelledError
                await reporter.stage("finalizing", 99.0)
                output_size = await self.storage.save(key, output_path)
                if await reporter.is_cancel_requested():
                    raise ConversionCancelledError
                await self._finalize(job_id, key, output_size, target)
        except BaseException:
            await self.storage.delete(key)
            raise

    async def _finalize(
        self,
        job_id: uuid.UUID,
        output_key: str,
        output_size: int,
        target: OutputFormat,
    ) -> None:
        async with self.factory() as session:
            job = await session.scalar(
                select(ConversionJob).where(ConversionJob.id == job_id).with_for_update()
            )
            if (
                job is None
                or job.status != ConversionStatus.PROCESSING
                or job.worker_id != self.worker_id
                or job.cancel_requested_at is not None
            ):
                raise ConversionCancelledError
            if await session.scalar(
                select(ConversionOutput.id).where(ConversionOutput.conversion_job_id == job.id)
            ):
                raise ConversionFailedError(detail="job already has an output")
            source = await session.get(MediaFile, job.source_file_id)
            if source is None:
                raise ConversionFailedError("The source file is no longer available.")
            ensure_job_transition(job, ConversionStatus.COMPLETED)
            await lock_workspace(session, job.workspace_id)
            await ensure_room(session, job.workspace_id, self.settings, output_size)
            output_file = build_output_file(
                workspace_id=job.workspace_id,
                folder_id=source.folder_id,
                display_name=build_output_filename(source.display_name, target.extension),
                storage_key=output_key,
                media_type=target.media_type,
                detected_format=target.name,
                size_bytes=output_size,
                expires_at=source.expires_at,
            )
            session.add(output_file)
            await session.flush()
            session.add(ConversionOutput(conversion_job_id=job.id, media_file_id=output_file.id))
            workspace = await session.get(Workspace, job.workspace_id)
            if workspace is not None:
                workspace.updated_at = _now()
            job.status = ConversionStatus.COMPLETED
            job.completed_at = _now()
            job.progress_stage = "completed"
            job.progress_percent = 100.0
            job.worker_id = None
            job.heartbeat_at = _now()
            job.error_message = None
            job.failure_code = None
            await session.commit()

    def request_stop(self) -> None:
        self.stop_requested.set()

    async def _finish_active_tasks(self) -> None:
        if not self.tasks:
            return
        done, pending = await asyncio.wait(
            self.tasks, timeout=self.settings.worker_shutdown_grace_seconds
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*done, *pending, return_exceptions=True)


def _safe_suffix(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    return suffix if SAFE_EXTENSION.match(suffix) else ""


async def run_worker(
    factory: async_sessionmaker[AsyncSession],
    storage: Storage,
    settings: Settings,
    *,
    once: bool = False,
) -> None:
    worker = ConversionWorker(factory, storage, settings)
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):
            loop.add_signal_handler(sig, worker.request_stop)
    await worker.run(once=once)


def _now() -> datetime:
    return datetime.now(UTC)
