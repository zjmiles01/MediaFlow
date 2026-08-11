import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, exists, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.media.registry import get_output_format
from app.models import (
    AccountSession,
    AnonymousSession,
    ConversionJob,
    ConversionStatus,
    MediaFile,
    UploadReservation,
    Workspace,
    WorkspaceType,
)
from app.services.job_queue import ensure_job_transition
from app.storage import Storage, StorageError, output_key

logger = logging.getLogger(__name__)

EXPIRING_TYPES = (WorkspaceType.QUICK, WorkspaceType.TEMPORARY)
COMPLETED_UPLOAD_RETENTION = timedelta(hours=1)
CLEANUP_LOCK_ID = 4_061_946_569


async def acquire_cleanup_lock(session: AsyncSession) -> bool:
    """Stop concurrent workers reclaiming the same rows; pair with release_cleanup_lock."""
    if session.bind is None or session.bind.dialect.name != "postgresql":
        return True
    return bool(
        await session.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": CLEANUP_LOCK_ID})
    )


async def release_cleanup_lock(session: AsyncSession) -> None:
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        await session.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": CLEANUP_LOCK_ID})


@dataclass(slots=True)
class CleanupReport:
    workspaces_deleted: int = 0
    files_deleted: int = 0
    sessions_deleted: int = 0
    account_sessions_deleted: int = 0
    jobs_failed: int = 0
    jobs_requeued: int = 0
    jobs_cancelled: int = 0
    uploads_discarded: int = 0
    failures: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures


async def cleanup_expired(
    session: AsyncSession,
    storage: Storage,
    *,
    now: datetime | None = None,
    dry_run: bool = False,
    stale_after: timedelta = timedelta(minutes=30),
    retry_delay: timedelta = timedelta(seconds=5),
) -> CleanupReport:
    cutoff = now or datetime.now(UTC)
    report = CleanupReport()
    await _cleanup_uploads(session, storage, cutoff, dry_run, report)
    await _cleanup_workspaces(session, storage, cutoff, dry_run, report)
    await _cleanup_sessions(session, cutoff, dry_run, report)
    await _cleanup_account_sessions(session, cutoff, dry_run, report)
    await _recover_stale_jobs(
        session, storage, cutoff - stale_after, cutoff, retry_delay, dry_run, report
    )
    return report


async def _cleanup_uploads(
    session: AsyncSession,
    storage: Storage,
    cutoff: datetime,
    dry_run: bool,
    report: CleanupReport,
) -> None:
    abandoned = (
        await session.scalars(
            select(UploadReservation).where(
                or_(
                    and_(
                        UploadReservation.completed_at.is_(None),
                        UploadReservation.expires_at <= cutoff,
                    ),
                    UploadReservation.completed_at <= cutoff - COMPLETED_UPLOAD_RETENTION,
                )
            )
        )
    ).all()

    for reservation in abandoned:
        if dry_run:
            report.uploads_discarded += 1
            continue
        try:
            if reservation.completed_at is None:
                await storage.delete(reservation.storage_key)
            await session.delete(reservation)
            await session.commit()
            report.uploads_discarded += 1
        except Exception as exc:
            await session.rollback()
            report.failures.append(f"upload {reservation.id}: {exc}")
            logger.exception("failed to discard abandoned upload %s", reservation.id)


async def _cleanup_workspaces(
    session: AsyncSession,
    storage: Storage,
    cutoff: datetime,
    dry_run: bool,
    report: CleanupReport,
) -> None:
    expired = (
        await session.scalars(
            select(Workspace).where(
                Workspace.workspace_type.in_(EXPIRING_TYPES),
                Workspace.expires_at.is_not(None),
                Workspace.expires_at <= cutoff,
            )
        )
    ).all()

    for workspace in expired:
        keys = (
            await session.scalars(
                select(MediaFile.storage_key).where(MediaFile.workspace_id == workspace.id)
            )
        ).all()

        if dry_run:
            report.workspaces_deleted += 1
            report.files_deleted += len(keys)
            continue

        stranded = False
        for key in keys:
            try:
                if await storage.delete(key):
                    report.files_deleted += 1
            except (OSError, StorageError) as exc:
                stranded = True
                report.failures.append(f"workspace {workspace.id}: {key}: {exc}")
                logger.warning("failed to delete %s for workspace %s", key, workspace.id)

        # leaving the rows in place keeps the stored files reachable for the next run
        if stranded:
            continue

        try:
            await session.delete(workspace)
            await session.commit()
            report.workspaces_deleted += 1
        except Exception as exc:
            await session.rollback()
            report.failures.append(f"workspace {workspace.id}: {exc}")
            logger.exception("failed to delete workspace %s", workspace.id)


async def _cleanup_sessions(
    session: AsyncSession, cutoff: datetime, dry_run: bool, report: CleanupReport
) -> None:
    has_workspace = exists().where(Workspace.anonymous_session_id == AnonymousSession.id)
    expired = (
        await session.scalars(
            select(AnonymousSession).where(
                AnonymousSession.expires_at <= cutoff, ~has_workspace.correlate(AnonymousSession)
            )
        )
    ).all()

    for anonymous in expired:
        if dry_run:
            report.sessions_deleted += 1
            continue
        try:
            await session.delete(anonymous)
            await session.commit()
            report.sessions_deleted += 1
        except Exception as exc:
            await session.rollback()
            report.failures.append(f"session {anonymous.id}: {exc}")
            logger.exception("failed to delete anonymous session %s", anonymous.id)


async def _cleanup_account_sessions(
    session: AsyncSession, cutoff: datetime, dry_run: bool, report: CleanupReport
) -> None:
    expired = list(
        await session.scalars(select(AccountSession).where(AccountSession.expires_at <= cutoff))
    )
    for account_session in expired:
        if dry_run:
            report.account_sessions_deleted += 1
            continue
        try:
            await session.delete(account_session)
            await session.commit()
            report.account_sessions_deleted += 1
        except Exception as exc:
            await session.rollback()
            report.failures.append(f"account session {account_session.id}: {exc}")
            logger.exception("failed to delete account session %s", account_session.id)


async def _recover_stale_jobs(
    session: AsyncSession,
    storage: Storage,
    stale_before: datetime,
    recovered_at: datetime,
    retry_delay: timedelta,
    dry_run: bool,
    report: CleanupReport,
) -> None:
    stale = list(
        await session.scalars(
            select(ConversionJob).where(
                ConversionJob.status == ConversionStatus.PROCESSING,
                func.coalesce(
                    ConversionJob.heartbeat_at,
                    ConversionJob.claimed_at,
                    ConversionJob.started_at,
                    ConversionJob.created_at,
                )
                <= stale_before,
            )
        )
    )
    for job in stale:
        cancelled = job.cancel_requested_at is not None
        retryable = not cancelled and job.attempt_count < job.max_attempts
        if dry_run:
            if cancelled:
                ensure_job_transition(job, ConversionStatus.CANCELLED)
                report.jobs_cancelled += 1
            elif retryable:
                ensure_job_transition(job, ConversionStatus.PENDING)
                report.jobs_requeued += 1
            else:
                ensure_job_transition(job, ConversionStatus.FAILED)
                report.jobs_failed += 1
            continue
        try:
            target = get_output_format(job.target_format)
            await storage.delete(output_key(job.workspace_id, job.id, target.extension))
            job.worker_id = None
            job.heartbeat_at = None
            job.progress_percent = None
            job.failure_code = "stale_heartbeat"
            if cancelled:
                job.status = ConversionStatus.CANCELLED
                job.progress_stage = "cancelled"
                job.completed_at = recovered_at
                report.jobs_cancelled += 1
            elif retryable:
                job.status = ConversionStatus.PENDING
                job.progress_stage = "retrying"
                job.queued_at = recovered_at
                job.next_attempt_at = recovered_at + retry_delay
                job.error_message = "The conversion was interrupted and will retry shortly."
                report.jobs_requeued += 1
            else:
                job.status = ConversionStatus.FAILED
                job.progress_stage = "failed"
                job.completed_at = recovered_at
                job.error_message = "The conversion was interrupted. Start it again."
                report.jobs_failed += 1
            await session.commit()
        except Exception as exc:
            await session.rollback()
            report.failures.append(f"conversion job {job.id}: {exc}")
            logger.exception("failed to mark conversion job %s stale", job.id)
