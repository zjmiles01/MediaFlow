import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AnonymousSession,
    ConversionJob,
    ConversionOutput,
    ConversionStatus,
    Folder,
    MediaFile,
    MediaFileStatus,
    MediaType,
    User,
    Workspace,
    WorkspaceType,
)

LATER = datetime.now(UTC) + timedelta(hours=1)


async def make_user(session: AsyncSession) -> User:
    user = User(email=f"{uuid.uuid4().hex}@mediaflow.test", password_hash="not-a-real-hash")
    session.add(user)
    await session.flush()
    return user


async def make_anonymous_session(session: AsyncSession) -> AnonymousSession:
    anonymous = AnonymousSession(token_hash=uuid.uuid4().hex, expires_at=LATER)
    session.add(anonymous)
    await session.flush()
    return anonymous


async def make_workspace(session: AsyncSession, **kwargs) -> Workspace:
    workspace = Workspace(**kwargs)
    session.add(workspace)
    await session.flush()
    return workspace


async def make_media_file(session: AsyncSession, workspace: Workspace, **kwargs) -> MediaFile:
    kwargs.setdefault("storage_key", f"files/{workspace.id}/{uuid.uuid4().hex}.mov")
    media_file = MediaFile(
        workspace_id=workspace.id,
        original_name="clip.mov",
        display_name="clip.mov",
        media_type=MediaType.VIDEO,
        detected_format="mov",
        size_bytes=1024,
        status=MediaFileStatus.READY,
        **kwargs,
    )
    session.add(media_file)
    await session.flush()
    return media_file


async def test_quick_workspace_is_anonymous_and_expiring(db_session: AsyncSession) -> None:
    workspace = await make_workspace(
        db_session, name="Quick", workspace_type=WorkspaceType.QUICK, expires_at=LATER
    )

    assert workspace.id is not None
    assert workspace.owner_id is None
    assert workspace.anonymous_session_id is None


async def test_temporary_workspace_belongs_to_an_anonymous_session(
    db_session: AsyncSession,
) -> None:
    anonymous = await make_anonymous_session(db_session)

    workspace = await make_workspace(
        db_session,
        name="Temp",
        workspace_type=WorkspaceType.TEMPORARY,
        anonymous_session_id=anonymous.id,
        expires_at=LATER,
    )

    assert workspace.anonymous_session_id == anonymous.id


async def test_persistent_workspace_belongs_to_a_user_and_never_expires(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)

    workspace = await make_workspace(
        db_session, name="Mine", workspace_type=WorkspaceType.PERSISTENT, owner_id=user.id
    )

    assert workspace.owner_id == user.id
    assert workspace.expires_at is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"workspace_type": WorkspaceType.QUICK},
        {"workspace_type": WorkspaceType.TEMPORARY, "expires_at": LATER},
        {"workspace_type": WorkspaceType.PERSISTENT, "expires_at": LATER},
        {"workspace_type": WorkspaceType.PERSISTENT},
    ],
)
async def test_invalid_workspace_ownership_is_rejected(
    db_session: AsyncSession, kwargs: dict
) -> None:
    with pytest.raises(IntegrityError):
        await make_workspace(db_session, name="Invalid", **kwargs)


async def test_quick_workspace_cannot_have_an_owner(db_session: AsyncSession) -> None:
    user = await make_user(db_session)

    with pytest.raises(IntegrityError):
        await make_workspace(
            db_session,
            name="Quick",
            workspace_type=WorkspaceType.QUICK,
            owner_id=user.id,
            expires_at=LATER,
        )


async def test_user_email_is_unique(db_session: AsyncSession) -> None:
    user = await make_user(db_session)

    db_session.add(User(email=user.email, password_hash="another"))
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_folders_nest_within_one_workspace(db_session: AsyncSession) -> None:
    workspace = await make_workspace(
        db_session, name="Quick", workspace_type=WorkspaceType.QUICK, expires_at=LATER
    )
    parent = Folder(workspace_id=workspace.id, name="Raw")
    db_session.add(parent)
    await db_session.flush()
    child = Folder(workspace_id=workspace.id, parent_id=parent.id, name="2026")
    db_session.add(child)
    await db_session.flush()

    assert child.parent_id == parent.id


async def test_folder_parent_must_share_the_workspace(db_session: AsyncSession) -> None:
    first = await make_workspace(
        db_session, name="A", workspace_type=WorkspaceType.QUICK, expires_at=LATER
    )
    second = await make_workspace(
        db_session, name="B", workspace_type=WorkspaceType.QUICK, expires_at=LATER
    )
    parent = Folder(workspace_id=first.id, name="Raw")
    db_session.add(parent)
    await db_session.flush()

    db_session.add(Folder(workspace_id=second.id, parent_id=parent.id, name="Stolen"))
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_media_file_folder_must_share_the_workspace(db_session: AsyncSession) -> None:
    first = await make_workspace(
        db_session, name="A", workspace_type=WorkspaceType.QUICK, expires_at=LATER
    )
    second = await make_workspace(
        db_session, name="B", workspace_type=WorkspaceType.QUICK, expires_at=LATER
    )
    folder = Folder(workspace_id=first.id, name="Raw")
    db_session.add(folder)
    await db_session.flush()

    with pytest.raises(IntegrityError):
        await make_media_file(db_session, second, folder_id=folder.id)


async def test_storage_key_is_unique(db_session: AsyncSession) -> None:
    workspace = await make_workspace(
        db_session, name="Quick", workspace_type=WorkspaceType.QUICK, expires_at=LATER
    )
    media_file = await make_media_file(db_session, workspace)

    with pytest.raises(IntegrityError):
        await make_media_file(db_session, workspace, storage_key=media_file.storage_key)


async def test_conversion_job_output_uses_a_media_file(db_session: AsyncSession) -> None:
    workspace = await make_workspace(
        db_session, name="Quick", workspace_type=WorkspaceType.QUICK, expires_at=LATER
    )
    source = await make_media_file(db_session, workspace)
    output_file = await make_media_file(db_session, workspace)
    job = ConversionJob(workspace_id=workspace.id, source_file_id=source.id, target_format="mp4")
    db_session.add(job)
    await db_session.flush()
    db_session.add(ConversionOutput(conversion_job_id=job.id, media_file_id=output_file.id))
    await db_session.flush()

    outputs = (
        await db_session.scalars(
            select(ConversionOutput).where(ConversionOutput.conversion_job_id == job.id)
        )
    ).all()

    assert job.status is ConversionStatus.PENDING
    assert job.completed_at is None
    assert [output.media_file_id for output in outputs] == [output_file.id]


async def test_completed_job_requires_a_completion_time(db_session: AsyncSession) -> None:
    workspace = await make_workspace(
        db_session, name="Quick", workspace_type=WorkspaceType.QUICK, expires_at=LATER
    )
    source = await make_media_file(db_session, workspace)

    db_session.add(
        ConversionJob(
            workspace_id=workspace.id,
            source_file_id=source.id,
            target_format="mp4",
            status=ConversionStatus.COMPLETED,
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_failed_job_requires_an_error_message(db_session: AsyncSession) -> None:
    workspace = await make_workspace(
        db_session, name="Quick", workspace_type=WorkspaceType.QUICK, expires_at=LATER
    )
    source = await make_media_file(db_session, workspace)

    db_session.add(
        ConversionJob(
            workspace_id=workspace.id,
            source_file_id=source.id,
            target_format="mp4",
            status=ConversionStatus.FAILED,
            completed_at=datetime.now(UTC),
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_conversion_job_source_must_share_the_workspace(db_session: AsyncSession) -> None:
    first = await make_workspace(
        db_session, name="A", workspace_type=WorkspaceType.QUICK, expires_at=LATER
    )
    second = await make_workspace(
        db_session, name="B", workspace_type=WorkspaceType.QUICK, expires_at=LATER
    )
    source = await make_media_file(db_session, first)

    db_session.add(
        ConversionJob(workspace_id=second.id, source_file_id=source.id, target_format="mp4")
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_timestamps_are_populated(db_session: AsyncSession) -> None:
    workspace = await make_workspace(
        db_session, name="Quick", workspace_type=WorkspaceType.QUICK, expires_at=LATER
    )

    assert workspace.created_at is not None
    assert workspace.updated_at is not None
