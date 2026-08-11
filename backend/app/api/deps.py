import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.models import AnonymousSession, User, Workspace
from app.services.account_auth import AccountPrincipal, require_account
from app.services.anonymous_session import require_session
from app.services.persistent_workspace import get_workspace as get_persistent_workspace
from app.services.temporary_workspace import get_workspace
from app.storage import ScratchSpace, Storage


def provide_storage(request: Request) -> Storage:
    return request.app.state.storage


def provide_scratch(request: Request) -> ScratchSpace:
    return request.app.state.scratch


def provide_session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    return request.app.state.session_factory


SessionDep = Annotated[AsyncSession, Depends(get_session)]
SessionFactoryDep = Annotated[async_sessionmaker[AsyncSession], Depends(provide_session_factory)]
StorageDep = Annotated[Storage, Depends(provide_storage)]
ScratchDep = Annotated[ScratchSpace, Depends(provide_scratch)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


async def provide_account_principal(
    request: Request, db: SessionDep, settings: SettingsDep
) -> AccountPrincipal:
    return await require_account(request, db, settings)


AccountPrincipalDep = Annotated[AccountPrincipal, Depends(provide_account_principal)]


async def provide_current_user(principal: AccountPrincipalDep) -> User:
    return principal.user


CurrentUserDep = Annotated[User, Depends(provide_current_user)]


async def provide_anonymous_session(
    request: Request, db: SessionDep, settings: SettingsDep
) -> AnonymousSession:
    return await require_session(request, db, settings)


AnonymousSessionDep = Annotated[AnonymousSession, Depends(provide_anonymous_session)]


async def provide_temporary_workspace(
    workspace_id: uuid.UUID, db: SessionDep, anonymous: AnonymousSessionDep
) -> Workspace:
    return await get_workspace(db, anonymous, workspace_id)


TemporaryWorkspaceDep = Annotated[Workspace, Depends(provide_temporary_workspace)]


async def provide_persistent_workspace(
    workspace_id: uuid.UUID, db: SessionDep, user: CurrentUserDep
) -> Workspace:
    return await get_persistent_workspace(db, user, workspace_id)


PersistentWorkspaceDep = Annotated[Workspace, Depends(provide_persistent_workspace)]
