from __future__ import annotations

from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import views
from app.contracts.event_pages import EventPageOut


async def get_event(event_id: UUID, workspace: OperationContext, db: AsyncSession) -> EventPageOut:
    return EventPageOut.model_validate(
        await views.event_with_families(db, workspace.workspace_id, event_id)
    )
