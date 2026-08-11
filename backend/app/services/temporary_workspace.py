import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    FolderNotFoundError,
    MediaFileNotFoundError,
    WorkspaceExpiredError,
    WorkspaceNotFoundError,
)
from app.models import (
    AnonymousSession,
    ConversionJob,
    ConversionOutput,
    Folder,
    MediaFile,
    MediaFileStatus,
    Workspace,
    WorkspaceType,
)
from app.models.mixins import as_utc
from app.services.workspace_deletion import delete_workspace as delete_workspace_with_storage
from app.storage import Storage

DEFAULT_WORKSPACE_NAME = "Untitled workspace"
MAX_NAME_LENGTH = 120


@dataclass(frozen=True, slots=True)
class WorkspaceUsage:
    file_count: int
    total_bytes: int


def expiry_for(settings: Settings) -> datetime:
    return datetime.now(UTC) + timedelta(hours=settings.temporary_workspace_ttl_hours)


def is_expired(workspace: Workspace) -> bool:
    return workspace.expires_at is not None and as_utc(workspace.expires_at) <= datetime.now(UTC)


def clean_name(name: str | None, fallback: str = DEFAULT_WORKSPACE_NAME) -> str:
    cleaned = " ".join((name or "").split())[:MAX_NAME_LENGTH]
    return cleaned or fallback


async def create_workspace(
    db: AsyncSession, session: AnonymousSession, settings: Settings, name: str | None
) -> Workspace:
    workspace = Workspace(
        name=clean_name(name),
        workspace_type=WorkspaceType.TEMPORARY,
        anonymous_session_id=session.id,
        expires_at=expiry_for(settings),
    )
    db.add(workspace)
    await db.commit()
    return workspace


async def list_workspaces(db: AsyncSession, session: AnonymousSession) -> list[Workspace]:
    result = await db.scalars(
        select(Workspace)
        .where(
            Workspace.anonymous_session_id == session.id,
            Workspace.workspace_type == WorkspaceType.TEMPORARY,
            Workspace.expires_at > datetime.now(UTC),
        )
        .order_by(Workspace.created_at.desc())
    )
    return list(result)


async def get_workspace(
    db: AsyncSession, session: AnonymousSession, workspace_id: uuid.UUID
) -> Workspace:
    workspace = await db.scalar(
        select(Workspace).where(
            Workspace.id == workspace_id,
            Workspace.anonymous_session_id == session.id,
            Workspace.workspace_type == WorkspaceType.TEMPORARY,
        )
    )
    if workspace is None:
        raise WorkspaceNotFoundError
    if is_expired(workspace):
        raise WorkspaceExpiredError
    return workspace


async def usage(db: AsyncSession, workspace_id: uuid.UUID) -> WorkspaceUsage:
    row = (
        await db.execute(
            select(
                func.count(MediaFile.id), func.coalesce(func.sum(MediaFile.size_bytes), 0)
            ).where(
                MediaFile.workspace_id == workspace_id,
                MediaFile.status != MediaFileStatus.DELETED,
            )
        )
    ).one()
    return WorkspaceUsage(file_count=row[0], total_bytes=row[1])


async def get_folder(db: AsyncSession, workspace: Workspace, folder_id: uuid.UUID) -> Folder:
    folder = await db.scalar(
        select(Folder).where(Folder.id == folder_id, Folder.workspace_id == workspace.id)
    )
    if folder is None:
        raise FolderNotFoundError
    return folder


async def get_file(db: AsyncSession, workspace: Workspace, file_id: uuid.UUID) -> MediaFile:
    media_file = await db.scalar(
        select(MediaFile).where(
            MediaFile.id == file_id,
            MediaFile.workspace_id == workspace.id,
            MediaFile.status != MediaFileStatus.DELETED,
        )
    )
    if media_file is None:
        raise MediaFileNotFoundError
    return media_file


async def list_folders(db: AsyncSession, workspace_id: uuid.UUID) -> list[Folder]:
    result = await db.scalars(
        select(Folder).where(Folder.workspace_id == workspace_id).order_by(Folder.name)
    )
    return list(result)


async def list_files(db: AsyncSession, workspace_id: uuid.UUID) -> list[MediaFile]:
    result = await db.scalars(
        select(MediaFile)
        .where(
            MediaFile.workspace_id == workspace_id,
            MediaFile.status != MediaFileStatus.DELETED,
        )
        .order_by(MediaFile.created_at)
    )
    return list(result)


async def list_jobs(
    db: AsyncSession, workspace_id: uuid.UUID
) -> list[tuple[ConversionJob, uuid.UUID | None]]:
    result = await db.execute(
        select(ConversionJob, ConversionOutput.media_file_id)
        .outerjoin(ConversionOutput, ConversionOutput.conversion_job_id == ConversionJob.id)
        .where(ConversionJob.workspace_id == workspace_id)
        .order_by(ConversionJob.created_at)
    )
    return [(job, output_file_id) for job, output_file_id in result.all()]


async def delete_workspace(db: AsyncSession, storage: Storage, workspace: Workspace) -> int:
    return await delete_workspace_with_storage(db, storage, workspace)
