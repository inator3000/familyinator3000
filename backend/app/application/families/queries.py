from __future__ import annotations

from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import views
from app.application.families.warnings import family_warnings
from app.contracts.families import FamilyOut


async def get_family(family_id: UUID, workspace: OperationContext, db: AsyncSession) -> FamilyOut:
    page = await views.family_page(db, workspace.workspace_id, family_id)
    return FamilyOut.model_validate(
        {**page, "warnings": await family_warnings(db, workspace, family_id)}
    )
