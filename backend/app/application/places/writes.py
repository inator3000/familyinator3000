"""Writes of places shared by the place commands and the event and source
commands that name a place."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from inator_backend_kit import workspace_owned_row_or_error
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.archive import store
from app.application.archive.places import PlaceIndex
from app.contracts.places import PlaceNameIn, PlaceParentIn
from app.domain import places as place_rules
from db.models import Place, PlaceName, PlaceParent


async def get_place(
    db: AsyncSession, workspace_id: UUID, place_id: UUID, path: str | None = None
) -> Place:
    return await workspace_owned_row_or_error(
        db,
        Place,
        place_id,
        workspace_id,
        error_factory=lambda _detail: errors.place_not_found(path),
        detail="Place not found",
    )


async def check_place(
    db: AsyncSession, workspace_id: UUID, place_id: UUID | None, path: str = "place_id"
) -> None:
    """A place named by an event or a source is of this workspace."""

    if place_id is not None:
        await get_place(db, workspace_id, place_id, path)


async def replace_names(
    db: AsyncSession, workspace_id: UUID, place: Place, names: Sequence[PlaceNameIn]
) -> None:
    await db.execute(
        delete(PlaceName).where(
            PlaceName.workspace_id == workspace_id, PlaceName.place_id == place.id
        ),
        execution_options={"synchronize_session": False},
    )
    for position, item in enumerate(names):
        row = PlaceName(
            workspace_id=workspace_id,
            place_id=place.id,
            position=position,
            name=item.name,
            lang=item.lang,
        )
        store.write_date(row, item.valid.value() if item.valid else None)  # type: ignore[arg-type]
        db.add(row)
    await db.flush()


async def replace_parents(
    db: AsyncSession,
    workspace_id: UUID,
    place: Place,
    parents: Sequence[PlaceParentIn],
    index: PlaceIndex,
) -> None:
    """Make the place's jurisdictions the list sent: each parent of this
    workspace (404 with the item's path) and none inside the place itself
    (422 ``place.cycle``)."""

    for position, item in enumerate(parents):
        if item.parent_id not in index:
            raise errors.place_not_found(f"parents[{position}].parent_id")
        if place_rules.would_cycle(index.places, place.id, [item.parent_id]) is not None:
            raise errors.place_cycle(f"parents[{position}].parent_id")
    await db.execute(
        delete(PlaceParent).where(
            PlaceParent.workspace_id == workspace_id, PlaceParent.place_id == place.id
        ),
        execution_options={"synchronize_session": False},
    )
    for position, item in enumerate(parents):
        row = PlaceParent(
            workspace_id=workspace_id,
            place_id=place.id,
            parent_id=item.parent_id,
            position=position,
        )
        store.write_date(row, item.valid.value() if item.valid else None)  # type: ignore[arg-type]
        db.add(row)
    await db.flush()
