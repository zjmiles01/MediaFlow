import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.models import ConversionJob, ConversionStatus

QUEUE_LOCK_ID = 4_061_946_568
TERMINAL_STATUSES = (
    ConversionStatus.COMPLETED,
    ConversionStatus.FAILED,
    ConversionStatus.CANCELLED,
)
VALID_JOB_TRANSITIONS = {
    ConversionStatus.PENDING: {ConversionStatus.PROCESSING, ConversionStatus.CANCELLED},
    ConversionStatus.PROCESSING: {
        ConversionStatus.PENDING,
        ConversionStatus.COMPLETED,
        ConversionStatus.FAILED,
        ConversionStatus.CANCELLED,
    },
    ConversionStatus.COMPLETED: set(),
    ConversionStatus.FAILED: set(),
    ConversionStatus.CANCELLED: set(),
}


def ensure_job_transition(job: ConversionJob, target: ConversionStatus) -> None:
    if target not in VALID_JOB_TRANSITIONS[job.status]:
        raise ValueError(f"invalid conversion transition: {job.status} -> {target}")


async def claim_next_job(
    session: AsyncSession, worker_id: str, settings: Settings
) -> ConversionJob | None:
    now = datetime.now(UTC)
    dialect = session.bind.dialect.name if session.bind is not None else ""
    if dialect == "postgresql":
        await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": QUEUE_LOCK_ID})

    processing = await session.scalar(
        select(func.count())
        .select_from(ConversionJob)
        .where(ConversionJob.status == ConversionStatus.PROCESSING)
    )
    if processing is not None and processing >= settings.worker_concurrency:
        await session.rollback()
        return None

    statement = (
        select(ConversionJob)
        .where(
            ConversionJob.status == ConversionStatus.PENDING,
            or_(
                ConversionJob.next_attempt_at.is_(None),
                ConversionJob.next_attempt_at <= now,
            ),
        )
        .order_by(ConversionJob.next_attempt_at.asc().nullsfirst(), ConversionJob.queued_at)
        .limit(1)
    )
    if dialect == "postgresql":
        statement = statement.with_for_update(skip_locked=True)
    job = await session.scalar(statement)
    if job is None:
        await session.rollback()
        return None

    ensure_job_transition(job, ConversionStatus.PROCESSING)

    result = await session.execute(
        update(ConversionJob)
        .where(
            ConversionJob.id == job.id,
            ConversionJob.status == ConversionStatus.PENDING,
        )
        .values(
            status=ConversionStatus.PROCESSING,
            claimed_at=now,
            heartbeat_at=now,
            started_at=func.coalesce(ConversionJob.started_at, now),
            progress_stage="probing",
            progress_percent=None,
            attempt_count=ConversionJob.attempt_count + 1,
            next_attempt_at=None,
            worker_id=worker_id,
            error_message=None,
        )
    )
    if result.rowcount != 1:
        await session.rollback()
        return None
    await session.commit()
    await session.refresh(job)
    return job


async def request_cancellation(session: AsyncSession, job: ConversionJob) -> ConversionJob:
    # re-read under a row lock so a worker cannot claim the job between the check and the write
    await session.refresh(job, with_for_update=True)
    if job.status in TERMINAL_STATUSES:
        return job
    now = datetime.now(UTC)
    if job.status == ConversionStatus.PENDING:
        ensure_job_transition(job, ConversionStatus.CANCELLED)
        job.status = ConversionStatus.CANCELLED
        job.completed_at = now
        job.progress_stage = "cancelled"
        job.progress_percent = None
        job.cancel_requested_at = job.cancel_requested_at or now
        job.worker_id = None
        job.error_message = None
    elif job.cancel_requested_at is None:
        job.cancel_requested_at = now
    await session.commit()
    return job


async def mark_cancelled(
    factory: async_sessionmaker[AsyncSession], job_id: uuid.UUID, worker_id: str
) -> None:
    async with factory() as session:
        job = await _owned_processing_job(session, job_id, worker_id)
        if job is None:
            return
        ensure_job_transition(job, ConversionStatus.CANCELLED)
        job.status = ConversionStatus.CANCELLED
        job.completed_at = datetime.now(UTC)
        job.progress_stage = "cancelled"
        job.progress_percent = None
        job.worker_id = None
        job.error_message = None
        await session.commit()


async def fail_or_retry_job(
    factory: async_sessionmaker[AsyncSession],
    job_id: uuid.UUID,
    worker_id: str,
    settings: Settings,
    *,
    message: str,
    failure_code: str,
    retryable: bool,
) -> None:
    async with factory() as session:
        job = await _owned_processing_job(session, job_id, worker_id)
        if job is None:
            return
        now = datetime.now(UTC)
        job.failure_code = failure_code
        job.worker_id = None
        job.heartbeat_at = None
        job.progress_percent = None
        if job.cancel_requested_at is not None:
            ensure_job_transition(job, ConversionStatus.CANCELLED)
            job.status = ConversionStatus.CANCELLED
            job.progress_stage = "cancelled"
            job.completed_at = now
            job.error_message = None
        elif retryable and job.attempt_count < job.max_attempts:
            ensure_job_transition(job, ConversionStatus.PENDING)
            delay = settings.job_retry_delay_seconds * (2 ** max(0, job.attempt_count - 1))
            job.status = ConversionStatus.PENDING
            job.progress_stage = "retrying"
            job.next_attempt_at = now + timedelta(seconds=delay)
            job.queued_at = now
            job.error_message = "The conversion was interrupted and will retry shortly."
        else:
            ensure_job_transition(job, ConversionStatus.FAILED)
            job.status = ConversionStatus.FAILED
            job.progress_stage = "failed"
            job.completed_at = now
            job.error_message = message
        await session.commit()


async def release_interrupted_job(
    factory: async_sessionmaker[AsyncSession],
    job_id: uuid.UUID,
    worker_id: str,
    settings: Settings,
) -> None:
    await fail_or_retry_job(
        factory,
        job_id,
        worker_id,
        settings,
        message="The conversion was interrupted. Start it again.",
        failure_code="worker_interrupted",
        retryable=True,
    )


async def _owned_processing_job(
    session: AsyncSession, job_id: uuid.UUID, worker_id: str
) -> ConversionJob | None:
    return await session.scalar(
        select(ConversionJob)
        .where(
            ConversionJob.id == job_id,
            ConversionJob.status == ConversionStatus.PROCESSING,
            ConversionJob.worker_id == worker_id,
        )
        .with_for_update()
    )
