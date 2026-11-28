"""What the archive adds to backend-kit's workspace management.

The kit (``inator_backend_kit.workspace_management``) makes, renames and
deletes workspaces and manages their members and invite links; the archive
adds three things around it:

- a new workspace starts with the default name-form rules, as a new account's
  personal one does;
- a workspace is not deleted while an import or an undo runs in it (the
  archive is read-only then: ``409 import_in_progress``); the files go after the
  delete committed (the transport layer owns the disk);
- ``GET /workspaces/{id}`` says what the archive holds (``contents``), so
  Settings → General can say what a delete takes with it.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from inator_backend_kit.workspace_management import WorkspaceDetailOut
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.imports.preview import refuse_while_importing
from app.application.name_forms import rules as name_form_rules
from db.models import Family, Media, Person, Place, Source


class WorkspaceContentsOut(BaseModel):
    people: int
    families: int
    places: int
    sources: int
    media: int
    file_bytes: int


class FamilyWorkspaceDetailOut(WorkspaceDetailOut):
    contents: WorkspaceContentsOut


async def seed_new_workspace(db: AsyncSession, workspace: Any, _owner: Any) -> None:
    await name_form_rules.seed_workspace(db, workspace.id)


async def refuse_delete_while_importing(db: AsyncSession, workspace_id: UUID) -> None:
    await refuse_while_importing(db, workspace_id)


async def workspace_contents(db: AsyncSession, workspace_id: UUID) -> WorkspaceContentsOut:
    async def count(model: Any) -> int:
        return int(
            await db.scalar(
                select(func.count()).select_from(model).where(model.workspace_id == workspace_id)
            )
            or 0
        )

    file_bytes = await db.scalar(
        select(func.coalesce(func.sum(Media.size_bytes), 0)).where(
            Media.workspace_id == workspace_id
        )
    )
    return WorkspaceContentsOut(
        people=await count(Person),
        families=await count(Family),
        places=await count(Place),
        sources=await count(Source),
        media=await count(Media),
        file_bytes=int(file_bytes or 0),
    )


async def detail_extra(db: AsyncSession, workspace: Any, _membership: Any) -> dict[str, Any]:
    return {"contents": await workspace_contents(db, workspace.id)}
