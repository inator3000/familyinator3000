"""Settings → Research suggestions: the groups of research suggestions the archive makes
(``suggestions.SUGGESTION_GROUPS``), the same for every member; owners and editors switch
them."""

from __future__ import annotations

from inator_backend_kit.context import OperationContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store
from app.application.archive.suggestions import groups_off
from app.contracts.research import ResearchSettingIn, ResearchSettingsOut
from app.ports.persistence import UnitOfWorkFactory
from db.models import SuggestionGroupOff


async def get_settings(workspace: OperationContext, db: AsyncSession) -> ResearchSettingsOut:
    return ResearchSettingsOut(off=await groups_off(db, workspace.workspace_id))


async def set_group(
    payload: ResearchSettingIn,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> ResearchSettingsOut:
    """Turn one group on or off; switching it to what it already is changes nothing."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        row = await db.get(SuggestionGroupOff, (workspace_id, payload.group.value))
        if payload.on and row is not None:
            await db.delete(row)
        elif not payload.on and row is None:
            db.add(
                SuggestionGroupOff(workspace_id=workspace_id, suggestion_group=payload.group.value)
            )
        await db.flush()
        result = ResearchSettingsOut(off=await groups_off(db, workspace_id))
        await uow.commit()
        return result
