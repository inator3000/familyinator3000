"""Settings → Names: the archive's «Patronymics» switch (``archive_switches``).

On (the default) the Add and Edit forms ask for a patronymic and tree cards can show it;
off they leave the Patronymic field out unless a name already has one, the Suffix sits by the
surname, and the cards' patronymic line goes. Only the forms and the cards change: the names
kept and the display name read the same either way.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store
from app.contracts.tree import NameSettingsOut, NameSettingsPatch
from app.ports.persistence import UnitOfWorkFactory
from db.models import ArchiveSwitch


@dataclass(frozen=True)
class NameSettings:
    """The archive's name switches; a switch nobody set is at the default here."""

    patronymics: bool = True


async def load_settings(db: AsyncSession, workspace_id: UUID) -> NameSettings:
    own = [item.name for item in fields(NameSettings)]
    rows = (
        await db.execute(
            select(ArchiveSwitch.switch, ArchiveSwitch.enabled).where(
                ArchiveSwitch.workspace_id == workspace_id, ArchiveSwitch.switch.in_(own)
            )
        )
    ).all()
    return replace(NameSettings(), **{switch: on for switch, on in rows})


async def get_settings(workspace: OperationContext, db: AsyncSession) -> NameSettingsOut:
    settings = await load_settings(db, workspace.workspace_id)
    return NameSettingsOut.model_validate(settings, from_attributes=True)


async def set_settings(
    payload: NameSettingsPatch,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> NameSettingsOut:
    """Set the switches the payload names; the others stay as they are."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        for item in fields(NameSettings):
            value = getattr(payload, item.name)
            if value is None:
                continue
            row = await db.get(ArchiveSwitch, (workspace_id, item.name))
            if row is None:
                db.add(ArchiveSwitch(workspace_id=workspace_id, switch=item.name, enabled=value))
            else:
                row.enabled = value
        await db.flush()
        result = NameSettingsOut.model_validate(
            await load_settings(db, workspace_id), from_attributes=True
        )
        await uow.commit()
        return result
