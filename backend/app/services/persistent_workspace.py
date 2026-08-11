import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    InvalidWorkspaceClaimError,
    PersistentWorkspaceLimitError,
    WorkspaceAlreadyClaimedError,
    WorkspaceNotFoundError,
)
from app.models import AnonymousSession, MediaFile, User, Workspace, WorkspaceType
from app.services.temporary_workspace import clean_name


async def create_workspace(
    db: AsyncSession, user: User, settings: Settings, name: str | None
) -> Workspace:
    await db.execute(select(User.id).where(User.id == user.id).with_for_update())
    count = await db.scalar(
        select(func.count())
        .select_from(Workspace)
        .where(
            Workspace.owner_id == user.id,
            Workspace.workspace_type == WorkspaceType.PERSISTENT,
        )
    )
    if count >= settings.max_persistent_workspaces_per_user:
        raise PersistentWorkspaceLimitError
    workspace = Workspace(
        name=clean_name(name),
        workspace_type=WorkspaceType.PERSISTENT,
        owner_id=user.id,
        anonymous_session_id=None,
        expires_at=None,
    )
    db.add(workspace)
    await db.commit()
    return workspace


async def list_workspaces(db: AsyncSession, user: User) -> list[tuple[Workspace, int]]:
    rows = await db.execute(
        select(Workspace, func.count(MediaFile.id))
        .outerjoin(MediaFile, MediaFile.workspace_id == Workspace.id)
        .where(
            Workspace.owner_id == user.id,
            Workspace.workspace_type == WorkspaceType.PERSISTENT,
        )
        .group_by(Workspace.id)
        .order_by(Workspace.updated_at.desc())
    )
    return [(workspace, file_count) for workspace, file_count in rows.all()]


async def get_workspace(db: AsyncSession, user: User, workspace_id: uuid.UUID) -> Workspace:
    workspace = await db.scalar(
        select(Workspace).where(
            Workspace.id == workspace_id,
            Workspace.owner_id == user.id,
            Workspace.workspace_type == WorkspaceType.PERSISTENT,
        )
    )
    if workspace is None:
        raise WorkspaceNotFoundError
    return workspace


async def claim_workspace(
    db: AsyncSession,
    anonymous: AnonymousSession,
    user: User,
    workspace_id: uuid.UUID,
) -> Workspace:
    workspace = await db.scalar(
        select(Workspace).where(Workspace.id == workspace_id).with_for_update()
    )
    if workspace is None:
        raise WorkspaceNotFoundError
    if workspace.workspace_type is WorkspaceType.PERSISTENT:
        if workspace.owner_id == user.id:
            raise WorkspaceAlreadyClaimedError
        raise InvalidWorkspaceClaimError
    if (
        workspace.workspace_type is not WorkspaceType.TEMPORARY
        or workspace.anonymous_session_id != anonymous.id
    ):
        raise WorkspaceNotFoundError
    workspace.workspace_type = WorkspaceType.PERSISTENT
    workspace.owner_id = user.id
    workspace.anonymous_session_id = None
    workspace.expires_at = None
    for media_file in list(
        await db.scalars(select(MediaFile).where(MediaFile.workspace_id == workspace.id))
    ):
        media_file.expires_at = None
    await db.commit()
    return workspace
