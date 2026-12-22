"""Places: create, edit, delete, merge. Writers take the archive lock: the
no-cycle rule is checked against every place of the workspace."""

from __future__ import annotations

from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import clock, errors
from app.application.archive import edits, store
from app.application.archive.places import load_places
from app.application.places import queries, writes
from app.contracts.people import MergeText
from app.contracts.places import (
    PlaceCreate,
    PlaceDeletedOut,
    PlaceMergeCoordinates,
    PlaceMergedOut,
    PlaceMergeIn,
    PlaceOut,
    PlacePatch,
)
from app.ports.persistence import UnitOfWorkFactory
from db.models import Event, Media, Place, PlaceName, PlaceParent, Source, utc_now

_DATE_COLUMNS = (
    "date_qualifier",
    "date_calendar",
    "date_start_year",
    "date_start_month",
    "date_start_day",
    "date_end_year",
    "date_end_month",
    "date_end_day",
    "date_phrase",
    "date_earliest",
    "date_latest",
    "date_sort_key",
)


def _dated(row: PlaceName | PlaceParent) -> tuple:
    return tuple(getattr(row, column) for column in _DATE_COLUMNS)


async def create_place(
    payload: PlaceCreate,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> PlaceOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        index = await load_places(db, workspace_id, clock.today())
        place = Place(
            workspace_id=workspace_id,
            type=payload.type.value,
            latitude=payload.latitude,
            longitude=payload.longitude,
            note=payload.note,
        )
        db.add(place)
        await db.flush()
        await writes.replace_names(db, workspace_id, place, payload.names)
        await writes.replace_parents(db, workspace_id, place, payload.parents, index)
        result = PlaceOut.model_validate(await queries.place_page(db, workspace_id, place.id))
        await uow.commit()
        return result


async def update_place(
    place_id: UUID,
    payload: PlacePatch,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> PlaceOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        place = await writes.get_place(db, workspace_id, place_id)
        await edits.refuse_if_edited(db, place, payload.seen_version, workspace.actor_id)
        fields = payload.model_dump(exclude_unset=True)
        if payload.type is not None:
            place.type = payload.type.value
        for key in ("latitude", "longitude", "note"):
            if key in fields:
                setattr(place, key, fields[key])
        if payload.names is not None:
            await writes.replace_names(db, workspace_id, place, payload.names)
        if payload.parents is not None:
            index = await load_places(db, workspace_id, clock.today())
            await writes.replace_parents(db, workspace_id, place, payload.parents, index)
        edits.mark_edited(place, workspace.actor_id)
        await db.flush()
        result = PlaceOut.model_validate(await queries.place_page(db, workspace_id, place_id))
        await uow.commit()
        return result


async def _count(db: AsyncSession, statement) -> int:
    return (await db.execute(statement)).scalar_one()


async def delete_place(
    place_id: UUID,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> PlaceDeletedOut:
    """Only a place nothing uses: events, sources, media and places inside it make
    it 409 ``place.in_use`` (merge it into another instead)."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        place = await writes.get_place(db, workspace_id, place_id)
        used = {
            "events": await _count(
                db,
                select(func.count()).where(
                    Event.workspace_id == workspace_id, Event.place_id == place_id
                ),
            ),
            "sources": await _count(
                db,
                select(func.count()).where(
                    Source.workspace_id == workspace_id, Source.place_id == place_id
                ),
            ),
            "children": await _count(
                db,
                select(func.count()).where(
                    PlaceParent.workspace_id == workspace_id, PlaceParent.parent_id == place_id
                ),
            ),
            "media": await _count(
                db,
                select(func.count()).where(
                    Media.workspace_id == workspace_id, Media.place_id == place_id
                ),
            ),
        }
        if any(used.values()):
            raise errors.place_in_use(**used)
        await db.delete(place)
        await db.flush()
        await uow.commit()
        return PlaceDeletedOut(ok=True)


def _merge_fields(source: Place, target: Place) -> tuple[MergeText, PlaceMergeCoordinates]:
    """The place's own fields: the notes joined as two people's biographies are, the
    coordinates filled in where the target has none."""

    did, target.note = store.join_texts(target.note, source.note)
    note = MergeText(did)
    theirs, ours = queries.has_coordinates(source), queries.has_coordinates(target)
    if not theirs:
        return note, PlaceMergeCoordinates.KEPT if ours else PlaceMergeCoordinates.NONE
    if not ours:
        target.latitude, target.longitude = source.latitude, source.longitude
        return note, PlaceMergeCoordinates.TAKEN
    return note, (
        PlaceMergeCoordinates.SAME
        if _point(source) == _point(target)
        else PlaceMergeCoordinates.CONFLICT
    )


def _point(place: Place) -> tuple[float, float]:
    """The position to about a metre, as the merge dialog writes it: closer is the same."""

    assert place.latitude is not None and place.longitude is not None
    return round(place.latitude, 5), round(place.longitude, 5)


async def merge_places(
    place_id: UUID,
    payload: PlaceMergeIn,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    *,
    preview: bool = False,
) -> PlaceMergedOut:
    """Move everything of ``place_id`` to ``into`` and delete it: names
    (after the target's, an identical name and range once), jurisdictions,
    the places inside it, events, sources and media; the notes are joined, and a target
    without coordinates takes the source's (one with its own keeps them, and its type). A
    link that would put a place inside itself is left out; a merge that would close a loop
    through other places is refused (422 ``place.cycle``). The source's id then reads as the
    target's (``MergedRecord``), and an import that made it can no longer be undone. The
    preview runs the same merge and rolls it back."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        source = await writes.get_place(db, workspace_id, place_id)
        target = await writes.get_place(db, workspace_id, payload.into, "into")
        if source.id == target.id:
            raise errors.place_merge_self()
        index = await load_places(db, workspace_id, clock.today())

        names = index.name_rows.get(target.id, [])
        seen = {(row.name, row.lang, _dated(row)) for row in names}
        position = max((row.position for row in names), default=-1) + 1
        moved_names = moved_parents = kept_once = 0
        for row in index.name_rows.get(source.id, []):
            key = (row.name, row.lang, _dated(row))
            if key in seen:
                await db.delete(row)
                kept_once += 1
                continue
            seen.add(key)
            row.place_id, row.position = target.id, position
            position += 1
            moved_names += 1

        links = index.link_rows.get(target.id, [])
        seen_links = {(row.parent_id, _dated(row)) for row in links}
        position = max((row.position for row in links), default=-1) + 1
        for row in index.link_rows.get(source.id, []):
            key = (row.parent_id, _dated(row))
            if row.parent_id == target.id or key in seen_links:
                kept_once += key in seen_links
                await db.delete(row)
                continue
            seen_links.add(key)
            row.place_id, row.position = target.id, position
            position += 1
            moved_parents += 1

        moved_children = 0
        children: set[UUID] = set()
        for child_id, _link in index.places.children(source.id):
            for row in index.link_rows.get(child_id, []):
                if row.parent_id != source.id:
                    continue
                children.add(child_id)
                key = (target.id, _dated(row))
                others = {
                    (other.parent_id, _dated(other))
                    for other in index.link_rows.get(child_id, [])
                    if other is not row
                }
                if child_id == target.id or key in others:
                    kept_once += child_id != target.id
                    await db.delete(row)
                    continue
                row.parent_id = target.id
                moved_children += 1
        await db.flush()

        moved = {}
        for model, key in ((Event, "events"), (Source, "sources"), (Media, "media")):
            moved[key] = (
                await db.execute(
                    update(model)
                    .where(model.workspace_id == workspace_id, model.place_id == source.id)
                    .values(
                        place_id=target.id,
                        updated_at=utc_now(),
                        updated_by_id=workspace.actor_id,
                    ),
                    execution_options={"synchronize_session": False},
                )
            ).rowcount or 0
        note, coordinates = _merge_fields(source, target)
        await store.redirect(db, workspace_id, "place", source.id, target.id)
        await db.delete(source)
        edits.mark_edited(target, workspace.actor_id)
        await edits.mark_rows_edited(
            db, workspace_id, Place, children - {source.id, target.id}, workspace.actor_id
        )
        await db.flush()

        after = await load_places(db, workspace_id, clock.today())
        if any(pid in after.places.ancestors(pid) for pid in after.rows):
            raise errors.place_cycle("into")
        result = PlaceMergedOut.model_validate(
            {
                **await queries.place_page(db, workspace_id, target.id),
                "moved_names": moved_names,
                "moved_parents": moved_parents,
                "moved_events": moved["events"],
                "moved_sources": moved["sources"],
                "moved_media": moved["media"],
                "moved_children": moved_children,
                "kept_once": kept_once,
                "note_result": note,
                "coordinates_result": coordinates,
            }
        )
        if preview:
            return result
        await uow.commit()
        return result
