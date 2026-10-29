from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from inator_backend_kit import WorkspaceContext, uuid7
from inator_backend_kit.audit import ACTOR_ID_INFO_KEY, WORKSPACE_ID_INFO_KEY

from app.transport.dependencies import get_import_context
from db.models import User, Workspace


@pytest.mark.asyncio
async def test_workspace_operation_dependency_lets_viewers_read_but_not_write() -> None:
    user = User(
        id=uuid7(),
        username=f"user-{uuid7()}",
        password_hash="unused",
        locale="en-US",
        is_admin=False,
    )
    workspace = Workspace(id=uuid7(), name="Shared", kind="shared", personal_owner_user_id=None)
    context = WorkspaceContext(
        workspace=workspace,
        membership=SimpleNamespace(role="viewer"),
        user=user,
    )
    db = SimpleNamespace(info={})

    operation = await get_import_context(SimpleNamespace(method="GET"), context, db)

    assert operation.actor_id == user.id
    assert operation.workspace_id == workspace.id
    assert operation.role == "viewer"
    assert db.info == {
        ACTOR_ID_INFO_KEY: user.id,
        WORKSPACE_ID_INFO_KEY: workspace.id,
    }
    with pytest.raises(HTTPException) as denied:
        await get_import_context(SimpleNamespace(method="POST"), context, db)
    assert denied.value.status_code == 403
    assert denied.value.detail["code"] == "workspace_read_only"
