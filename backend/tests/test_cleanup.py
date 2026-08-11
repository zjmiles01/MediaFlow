import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AccountSession,
    AnonymousSession,
    ConversionJob,
    ConversionOutput,
    ConversionStatus,
    MediaFile,
    MediaFileStatus,
    MediaType,
    User,
    Workspace,
    WorkspaceType,
)
from app.services.cleanup import cleanup_expired
from app.storage import LocalStorage, StorageError, output_key, source_key
from tests.storage_helpers import DelegatingStorage


async def make_quick_conversion(
    session: AsyncSession, storage: LocalStorage, *, expires_in: timedelta
) -> Workspace:
    workspace = Workspace(
        name="Quick Convert",
        workspace_type=WorkspaceType.QUICK,
        expires_at=datetime.now(UTC) + expires_in,
    )
    session.add(workspace)
    await session.flush()

    files = []
    job_id = uuid.uuid4()
    for key in (
        source_key(workspace.id, "clip.wav"),
        output_key(workspace.id, job_id, "mp3"),
    ):
        await storage.save(key, b"stored bytes")
        media_file = MediaFile(
            workspace_id=workspace.id,
            original_name="clip.wav",
            display_name="clip.wav",
            storage_key=key,
            media_type=MediaType.AUDIO,
            detected_format="wav",
            size_bytes=12,
            status=MediaFileStatus.READY,
            expires_at=workspace.expires_at,
        )
        session.add(media_file)
        files.append(media_file)
    await session.flush()

    job = ConversionJob(
        id=job_id,
        workspace_id=workspace.id,
        source_file_id=files[0].id,
        target_format="mp3",
        status=ConversionStatus.COMPLETED,
        completed_at=datetime.now(UTC),
    )
    session.add(job)
    await session.flush()
    session.add(ConversionOutput(conversion_job_id=job.id, media_file_id=files[1].id))
    await session.commit()
    return workspace


async def test_cleanup_deletes_expired_workspaces_and_files(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    workspace = await make_quick_conversion(db_session, storage, expires_in=-timedelta(minutes=5))
    keys = (await db_session.scalars(select(MediaFile.storage_key))).all()

    report = await cleanup_expired(db_session, storage)

    assert report.ok
    assert report.workspaces_deleted == 1
    assert report.files_deleted == 2
    assert not any([await storage.exists(key) for key in keys])
    assert await db_session.get(Workspace, workspace.id) is None
    assert await db_session.scalar(select(func.count()).select_from(MediaFile)) == 0
    assert await db_session.scalar(select(func.count()).select_from(ConversionJob)) == 0
    assert await db_session.scalar(select(func.count()).select_from(ConversionOutput)) == 0


async def test_cleanup_keeps_unexpired_workspaces(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    workspace = await make_quick_conversion(db_session, storage, expires_in=timedelta(hours=1))

    report = await cleanup_expired(db_session, storage)

    assert report.workspaces_deleted == 0
    assert await db_session.get(Workspace, workspace.id) is not None


async def test_cleanup_never_touches_persistent_workspaces(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    user = User(email=f"{uuid.uuid4().hex}@mediaflow.test", password_hash="not-a-real-hash")
    db_session.add(user)
    await db_session.flush()
    persistent = Workspace(name="Mine", workspace_type=WorkspaceType.PERSISTENT, owner_id=user.id)
    db_session.add(persistent)
    await db_session.commit()

    report = await cleanup_expired(db_session, storage)

    assert report.workspaces_deleted == 0
    assert await db_session.get(Workspace, persistent.id) is not None


async def test_cleanup_survives_already_missing_storage_files(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    await make_quick_conversion(db_session, storage, expires_in=-timedelta(minutes=5))
    keys = (await db_session.scalars(select(MediaFile.storage_key))).all()
    for key in keys:
        await storage.delete(key)

    report = await cleanup_expired(db_session, storage)

    assert report.ok
    assert report.workspaces_deleted == 1
    assert report.files_deleted == 0


async def test_cleanup_keeps_workspaces_whose_files_could_not_be_deleted(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    await make_quick_conversion(db_session, storage, expires_in=-timedelta(minutes=5))
    await make_quick_conversion(db_session, storage, expires_in=-timedelta(minutes=5))

    report = await cleanup_expired(db_session, FlakyStorage(storage))

    assert report.ok is False
    assert len(report.failures) == 4
    assert report.workspaces_deleted == 0
    assert await db_session.scalar(select(func.count()).select_from(Workspace)) == 2


async def test_dry_run_reports_without_deleting(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    workspace = await make_quick_conversion(db_session, storage, expires_in=-timedelta(minutes=5))
    keys = (await db_session.scalars(select(MediaFile.storage_key))).all()

    report = await cleanup_expired(db_session, storage, dry_run=True)

    assert report.workspaces_deleted == 1
    assert report.files_deleted == 2
    assert all([await storage.exists(key) for key in keys])
    assert await db_session.get(Workspace, workspace.id) is not None


async def test_cleanup_uses_the_supplied_cutoff(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    await make_quick_conversion(db_session, storage, expires_in=timedelta(minutes=30))

    report = await cleanup_expired(db_session, storage, now=datetime.now(UTC) + timedelta(hours=2))

    assert report.workspaces_deleted == 1


class FlakyStorage(DelegatingStorage):
    async def delete(self, key: str) -> bool:
        raise StorageError("permission denied")


async def make_temporary_workspace(
    session: AsyncSession,
    storage: LocalStorage,
    *,
    session_expires_in: timedelta,
    workspace_expires_in: timedelta,
) -> tuple[AnonymousSession, Workspace]:
    anonymous = AnonymousSession(
        token_hash=uuid.uuid4().hex, expires_at=datetime.now(UTC) + session_expires_in
    )
    session.add(anonymous)
    await session.flush()
    workspace = Workspace(
        name="Clips",
        workspace_type=WorkspaceType.TEMPORARY,
        anonymous_session_id=anonymous.id,
        expires_at=datetime.now(UTC) + workspace_expires_in,
    )
    session.add(workspace)
    await session.flush()
    key = source_key(workspace.id, "clip.wav")
    await storage.save(key, b"stored bytes")
    session.add(
        MediaFile(
            workspace_id=workspace.id,
            original_name="clip.wav",
            display_name="clip.wav",
            storage_key=key,
            media_type=MediaType.AUDIO,
            detected_format="wav",
            size_bytes=12,
            status=MediaFileStatus.READY,
            expires_at=workspace.expires_at,
        )
    )
    await session.commit()
    return anonymous, workspace


async def test_cleanup_removes_expired_temporary_workspaces(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    _, workspace = await make_temporary_workspace(
        db_session,
        storage,
        session_expires_in=timedelta(hours=1),
        workspace_expires_in=-timedelta(minutes=5),
    )
    keys = (await db_session.scalars(select(MediaFile.storage_key))).all()

    report = await cleanup_expired(db_session, storage)

    assert report.workspaces_deleted == 1
    assert report.files_deleted == 1
    assert not any([await storage.exists(key) for key in keys])
    assert await db_session.get(Workspace, workspace.id) is None


async def test_cleanup_keeps_live_temporary_workspaces(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    _, workspace = await make_temporary_workspace(
        db_session,
        storage,
        session_expires_in=timedelta(hours=1),
        workspace_expires_in=timedelta(hours=1),
    )

    report = await cleanup_expired(db_session, storage)

    assert report.workspaces_deleted == 0
    assert await db_session.get(Workspace, workspace.id) is not None


async def test_cleanup_removes_expired_sessions_without_workspaces(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    anonymous = AnonymousSession(
        token_hash=uuid.uuid4().hex, expires_at=datetime.now(UTC) - timedelta(hours=1)
    )
    db_session.add(anonymous)
    await db_session.commit()

    report = await cleanup_expired(db_session, storage)

    assert report.sessions_deleted == 1
    assert await db_session.get(AnonymousSession, anonymous.id) is None


async def test_expired_session_keeps_its_live_workspaces(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    anonymous, workspace = await make_temporary_workspace(
        db_session,
        storage,
        session_expires_in=-timedelta(hours=1),
        workspace_expires_in=timedelta(hours=1),
    )

    report = await cleanup_expired(db_session, storage)

    assert report.sessions_deleted == 0
    assert await db_session.get(AnonymousSession, anonymous.id) is not None
    assert await db_session.get(Workspace, workspace.id) is not None


async def test_expired_session_and_workspace_are_both_removed(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    anonymous, workspace = await make_temporary_workspace(
        db_session,
        storage,
        session_expires_in=-timedelta(hours=1),
        workspace_expires_in=-timedelta(hours=1),
    )
    keys = (await db_session.scalars(select(MediaFile.storage_key))).all()

    report = await cleanup_expired(db_session, storage)

    assert report.workspaces_deleted == 1
    assert report.sessions_deleted == 1
    assert not any([await storage.exists(key) for key in keys])
    assert await db_session.get(Workspace, workspace.id) is None
    assert await db_session.get(AnonymousSession, anonymous.id) is None


async def test_cleanup_is_retryable_after_a_storage_failure(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    await make_temporary_workspace(
        db_session,
        storage,
        session_expires_in=-timedelta(hours=1),
        workspace_expires_in=-timedelta(hours=1),
    )

    failed = await cleanup_expired(db_session, FlakyStorage(storage))

    assert failed.ok is False
    assert await db_session.scalar(select(func.count()).select_from(Workspace)) == 1

    retried = await cleanup_expired(db_session, storage)

    assert retried.ok
    assert retried.workspaces_deleted == 1
    assert retried.sessions_deleted == 1
    assert await db_session.scalar(select(func.count()).select_from(Workspace)) == 0


async def test_dry_run_counts_sessions_too(db_session: AsyncSession, storage: LocalStorage) -> None:
    await make_temporary_workspace(
        db_session,
        storage,
        session_expires_in=-timedelta(hours=1),
        workspace_expires_in=-timedelta(hours=1),
    )

    report = await cleanup_expired(db_session, storage, dry_run=True)

    assert report.workspaces_deleted == 1
    assert await db_session.scalar(select(func.count()).select_from(Workspace)) == 1


async def test_cleanup_removes_expired_account_sessions(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    user = User(email="account@example.com", password_hash="hash")
    db_session.add(user)
    await db_session.flush()
    db_session.add(
        AccountSession(
            user_id=user.id,
            token_hash=uuid.uuid4().hex,
            expires_at=datetime.now(UTC) - timedelta(minutes=1),
        )
    )
    await db_session.commit()

    report = await cleanup_expired(db_session, storage)

    assert report.account_sessions_deleted == 1
    assert await db_session.scalar(select(func.count()).select_from(AccountSession)) == 0
    assert await db_session.get(User, user.id) is not None


async def test_cleanup_marks_stale_jobs_failed_without_deleting_persistent_workspace(
    db_session: AsyncSession, storage: LocalStorage
) -> None:
    user = User(email="owner@example.com", password_hash="hash")
    db_session.add(user)
    await db_session.flush()
    workspace = Workspace(name="Saved", workspace_type=WorkspaceType.PERSISTENT, owner_id=user.id)
    db_session.add(workspace)
    await db_session.flush()
    source = MediaFile(
        workspace_id=workspace.id,
        original_name="tone.wav",
        display_name="tone.wav",
        storage_key=f"sources/{workspace.id}/{uuid.uuid4().hex}.wav",
        media_type=MediaType.AUDIO,
        detected_format="wav",
        size_bytes=1,
        status=MediaFileStatus.READY,
    )
    db_session.add(source)
    await db_session.flush()
    job = ConversionJob(
        workspace_id=workspace.id,
        source_file_id=source.id,
        target_format="mp3",
        created_at=datetime.now(UTC) - timedelta(hours=2),
        status=ConversionStatus.PROCESSING,
        heartbeat_at=datetime.now(UTC) - timedelta(hours=2),
        worker_id="dead-worker",
        attempt_count=3,
        max_attempts=3,
    )
    db_session.add(job)
    await db_session.commit()

    report = await cleanup_expired(db_session, storage, stale_after=timedelta(minutes=30))

    await db_session.refresh(job)
    assert report.jobs_failed == 1
    assert job.status is ConversionStatus.FAILED
    assert job.completed_at is not None
    assert await db_session.get(Workspace, workspace.id) is not None


async def test_worker_reclaims_expired_workspaces_and_stale_jobs(
    db_session: AsyncSession, storage: LocalStorage, settings
) -> None:
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.worker import ConversionWorker

    workspace = Workspace(
        name="Quick Convert",
        workspace_type=WorkspaceType.QUICK,
        expires_at=datetime.now(UTC) - timedelta(minutes=5),
    )
    db_session.add(workspace)
    await db_session.flush()
    key = source_key(workspace.id, "tone.wav")
    await storage.save(key, b"audio")
    db_session.add(
        MediaFile(
            workspace_id=workspace.id,
            original_name="tone.wav",
            display_name="tone.wav",
            storage_key=key,
            media_type=MediaType.AUDIO,
            detected_format="wav",
            size_bytes=5,
            status=MediaFileStatus.READY,
        )
    )
    await db_session.commit()
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)

    worker = ConversionWorker(factory, storage, settings, worker_id="reclaimer")
    await worker.reclaim()

    async with factory() as session:
        assert await session.get(Workspace, workspace.id) is None
    assert await storage.head(key) is None


async def test_worker_reclamation_respects_its_interval(
    db_session: AsyncSession, storage: LocalStorage, settings
) -> None:
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.worker import ConversionWorker

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    worker = ConversionWorker(factory, storage, settings, worker_id="reclaimer")
    await worker.reclaim()
    first = worker._next_reclaim

    await worker.reclaim()

    assert worker._next_reclaim == first


async def test_worker_reclamation_can_be_disabled(
    db_session: AsyncSession, storage: LocalStorage, settings
) -> None:
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.worker import ConversionWorker

    workspace = Workspace(
        name="Quick Convert",
        workspace_type=WorkspaceType.QUICK,
        expires_at=datetime.now(UTC) - timedelta(minutes=5),
    )
    db_session.add(workspace)
    await db_session.commit()
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    disabled = settings.model_copy(update={"cleanup_interval_seconds": 0})

    await ConversionWorker(factory, storage, disabled, worker_id="idle").reclaim()

    async with factory() as session:
        assert await session.get(Workspace, workspace.id) is not None
