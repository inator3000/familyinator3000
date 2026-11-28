"""Whose account picture an account sees (backend-kit ``avatars``
``can_view``): its own (the kit's rule), the instance admin every account's
(Settings → Instance → Users), anyone else's only when the two share a
workspace, as with their name on the Members page."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from db.models import WorkspaceMembership


async def can_view_avatar(db: AsyncSession, viewer: Any, owner_id: UUID) -> bool:
    if getattr(viewer, "is_admin", False):
        return True
    theirs = aliased(WorkspaceMembership)
    shared = await db.execute(
        select(WorkspaceMembership.workspace_id)
        .join(theirs, theirs.workspace_id == WorkspaceMembership.workspace_id)
        .where(WorkspaceMembership.user_id == viewer.id, theirs.user_id == owner_id)
        .limit(1)
    )
    return shared.first() is not None
