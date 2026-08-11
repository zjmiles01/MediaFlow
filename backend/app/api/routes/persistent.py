from app.api.deps import provide_current_user, provide_persistent_workspace
from app.api.routes.workspace_router import build_workspace_router
from app.services import persistent_workspace

router = build_workspace_router(
    prefix="/workspaces",
    tags=["persistent-workspaces"],
    actor_dependency=provide_current_user,
    workspace_dependency=provide_persistent_workspace,
    create_workspace=persistent_workspace.create_workspace,
    list_workspaces=persistent_workspace.list_workspaces,
)
