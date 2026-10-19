from __future__ import annotations

from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import views
from app.contracts.families import FamilyOut


async def get_family(family_id: UUID, workspace: OperationContext, db: AsyncSession) -> FamilyOut:
    return FamilyOut.model_validate(await views.family_page(db, workspace.workspace_id, family_id))
