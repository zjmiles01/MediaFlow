import uuid

from fastapi import status

from app.api.deps import (
    AnonymousSessionDep,
    CurrentUserDep,
    SessionDep,
    SettingsDep,
    provide_anonymous_session,
    provide_temporary_workspace,
)
from app.api.routes.workspace_router import build_workspace_router, workspace_summary
from app.schemas.workspace import WorkspaceSummary
from app.services import persistent_workspace, temporary_workspace

router = build_workspace_router(
    prefix="/workspaces/temporary",
    tags=["temporary-workspaces"],
    actor_dependency=provide_anonymous_session,
    workspace_dependency=provide_temporary_workspace,
    create_workspace=temporary_workspace.create_workspace,
    list_workspaces=temporary_workspace.list_workspaces,
)


@router.post(
    "/{workspace_id}/claim",
    response_model=WorkspaceSummary,
    status_code=status.HTTP_200_OK,
)
async def claim_temporary_workspace(
    workspace_id: uuid.UUID,
    db: SessionDep,
    anonymous: AnonymousSessionDep,
    user: CurrentUserDep,
    settings: SettingsDep,
) -> WorkspaceSummary:
    workspace = await persistent_workspace.claim_workspace(db, anonymous, user, workspace_id)
    return workspace_summary(workspace)
