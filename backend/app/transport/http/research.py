from __future__ import annotations

from fastapi import APIRouter, Depends
from inator_backend_kit.context import OperationContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import research_settings
from app.contracts.research import ResearchSettingIn, ResearchSettingsOut
from app.transport.dependencies import get_db, get_family_context, mutation_uow_factory

router = APIRouter(tags=["research"])


@router.get("/research-settings", response_model=ResearchSettingsOut)
async def get_research_settings(
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """The archive's research suggestion groups that are off; every member reads them."""

    return await research_settings.get_settings(workspace=workspace, db=db)


@router.patch("/research-settings", response_model=ResearchSettingsOut)
async def update_research_settings(
    payload: ResearchSettingIn,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Turn one group on or off for the whole archive (owners and editors)."""

    return await research_settings.set_group(
        payload=payload, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )
