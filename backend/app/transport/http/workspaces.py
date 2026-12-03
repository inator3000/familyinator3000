"""The workspaces: backend-kit's list, management and pictures.

- ``GET /workspaces``: the caller's workspaces (``create_workspaces_router``).
- Management (``workspace_management``): make, rename and delete a workspace,
  members' roles, removing and leaving, invite links (``/workspace-invites``).
  A new workspace starts with the default name-form rules; a delete waits for
  an import or undo running in it (``409 import_in_progress``) and takes the
  workspace's files off the disk once it committed.
- Pictures (``workspace_avatars``): ``PUT``/``DELETE /workspaces/{id}/avatar``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol
from uuid import UUID

from fastapi import APIRouter
from inator_backend_kit import create_workspaces_router
from inator_backend_kit.workspace_avatars import (
    WorkspaceAvatarRouterConfig,
    create_workspace_avatar_router,
)
from inator_backend_kit.workspace_management import (
    WorkspaceManagementConfig,
    create_workspace_management_router,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import workspaces
from app.contracts.workspaces import FamilyWorkspaceDetailOut
from app.infrastructure import notifications
from app.infrastructure.file_store import get_file_store
from app.infrastructure.import_archives import get_import_archives
from app.transport.dependencies import jwt_workspace_config
from db.models import (
    ApiToken,
    BrowserSession,
    User,
    UserAvatar,
    WorkspaceAvatar,
    WorkspaceInvite,
)


class WorkspaceFolders(Protocol):
    """A store that keeps a folder per workspace (the files, the import uploads)."""

    def remove_workspace(self, workspace_id: UUID) -> None: ...


def create_router(
    *,
    file_store: Callable[[], WorkspaceFolders],
    import_archives: Callable[[], WorkspaceFolders],
) -> APIRouter:
    """The workspace routes; a delete takes the folders of the stores the providers give."""

    async def before_delete(db: AsyncSession, workspace: Any):
        await workspaces.refuse_delete_while_importing(db, workspace.id)
        workspace_id = workspace.id
        folders = (file_store(), import_archives())

        async def remove_files() -> None:
            for store in folders:
                store.remove_workspace(workspace_id)

        return remove_files

    async def forget_notifications(db: AsyncSession, workspace_id: UUID, user_id: UUID) -> None:
        await notifications.notifier().forget(db, user_id, workspace_id)

    router = APIRouter()
    router.include_router(create_workspaces_router(jwt_workspace_config))
    router.include_router(
        create_workspace_management_router(
            WorkspaceManagementConfig(
                workspaces=jwt_workspace_config,
                user_model=User,
                invite_model=WorkspaceInvite,
                browser_session_model=BrowserSession,
                api_token_model=ApiToken,
                on_create=workspaces.seed_new_workspace,
                before_delete=before_delete,
                detail_extra=workspaces.detail_extra,
                detail_response_model=FamilyWorkspaceDetailOut,
                # Each member's picture (Settings → Account), the initial without one.
                user_avatar_model=UserAvatar,
                # A former member keeps no notifications about the archive.
                on_member_removed=forget_notifications,
            )
        )
    )
    router.include_router(
        create_workspace_avatar_router(
            WorkspaceAvatarRouterConfig(model=WorkspaceAvatar, workspaces=jwt_workspace_config)
        )
    )
    return router


router = create_router(file_store=get_file_store, import_archives=get_import_archives)
