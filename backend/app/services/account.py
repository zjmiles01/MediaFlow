from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AccountDeletionConfirmationError
from app.models import User, Workspace, WorkspaceType
from app.services.account_auth import verify_password
from app.services.workspace_deletion import delete_workspace
from app.storage import Storage


async def delete_account(db: AsyncSession, storage: Storage, user: User, password: str) -> None:
    if not verify_password(user.password_hash, password):
        raise AccountDeletionConfirmationError
    workspaces = list(
        await db.scalars(
            select(Workspace).where(
                Workspace.owner_id == user.id,
                Workspace.workspace_type == WorkspaceType.PERSISTENT,
            )
        )
    )
    for workspace in workspaces:
        await delete_workspace(db, storage, workspace)
    await db.delete(user)
    await db.commit()
