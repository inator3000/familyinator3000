"""Photos that fit several missing files: whose is it?

A file uploaded for the missing files, or a member of a ZIP, whose name fits entries with
different paths is stored as a photo without links, under the name it was matched by
(``media.waiting_name``). It is listed with every path of that name still missing and what
each was shown with; a member picks one or several, or none, and then it is an ordinary
photo. A photo whose missing files are all gone meanwhile has nothing left to ask.
"""

from __future__ import annotations

from uuid import UUID

import anyio
from inator_backend_kit import close_clean_read_transaction
from inator_backend_kit.context import OperationContext
from inator_backend_kit.file_storage import CommitCheck
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.application import errors
from app.application.archive import edits, store
from app.application.imports import media_items
from app.application.imports.attach import (
    Entry,
    cut_squares,
    give_place,
    joined_record,
    link_entries,
    only_sources,
    read_entries,
    sharing_path,
)
from app.application.imports.missing import targets_of
from app.application.imports.places import Resolver
from app.application.imports.preview import refuse_while_importing
from app.application.media import decode
from app.application.media.cleanup import remove_stored, store_then_commit
from app.application.media.presenters import picture_urls
from app.ports.files import FileStore, Variant
from app.ports.persistence import UnitOfWorkFactory
from db.models import Media, Portrait, utc_now

# Photos listed at once, and paths offered for one name.
PHOTO_LIMIT = 50
CHOICE_LIMIT = 200


async def list_waiting(workspace: OperationContext, db: AsyncSession) -> dict:
    """The photos with a choice to make, oldest first, and by name the paths to choose from."""

    workspace_id = workspace.workspace_id
    waiting = list(
        (
            await db.execute(
                select(Media)
                .where(Media.workspace_id == workspace_id, Media.waiting_name.is_not(None))
                .order_by(Media.created_at, Media.id)
            )
        ).scalars()
    )
    if not waiting:
        return {"photos": [], "total": 0, "names": []}
    names = {photo.waiting_name for photo in waiting}
    by_name: dict[str, dict[str, list[Entry]]] = {}
    for entry in await read_entries(db, workspace_id):
        if entry.name in names:
            by_name.setdefault(entry.name, {}).setdefault(entry.path_key, []).append(entry)
    waiting = [photo for photo in waiting if photo.waiting_name in by_name]
    listed = waiting[:PHOTO_LIMIT]
    shown = {
        name: list(by_name[name].values())[:CHOICE_LIMIT]
        for name in dict.fromkeys(photo.waiting_name for photo in listed)
    }
    targets = await targets_of(
        db,
        workspace_id,
        {
            entries[0].id: [link for entry in entries for link in entry.links]
            for choices in shown.values()
            for entries in choices
        },
    )
    return {
        "photos": [
            {
                "id": photo.id,
                "name": photo.waiting_name,
                "title": photo.title,
                "file_name": photo.file_name,
                "content_type": photo.content_type,
                **picture_urls(photo),
            }
            for photo in listed
        ],
        "total": len(waiting),
        "names": [
            {
                "name": name,
                "total": len(by_name[name]),
                "choices": [
                    {
                        "entry_id": entries[0].id,
                        "path": entries[0].path,
                        "title": next((entry.title for entry in entries if entry.title), None),
                        "targets": targets.get(entries[0].id, []),
                    }
                    for entries in choices
                ],
            }
            for name, choices in shown.items()
        ],
    }


async def _waiting_photo(db: AsyncSession, workspace_id: UUID, media_id: UUID) -> Media:
    photo = await db.scalar(
        select(Media)
        .where(
            Media.workspace_id == workspace_id,
            Media.id == media_id,
            Media.waiting_name.is_not(None),
        )
        .execution_options(populate_existing=True)
    )
    if photo is None:
        raise errors.media_not_waiting()
    return photo


async def _chosen(
    db: AsyncSession, workspace_id: UUID, photo: Media, entry_ids: list[UUID]
) -> list[Entry]:
    """The entries picked, with those that share their paths; all must still wait."""

    entries = [
        entry for entry in await read_entries(db, workspace_id) if entry.name == photo.waiting_name
    ]
    picked = [entry for entry in entries if entry.id in set(entry_ids)]
    if len(picked) != len(set(entry_ids)):
        raise errors.missing_media_not_found()
    return sharing_path(entries, picked)


async def choose(
    media_id: UUID,
    entry_ids: list[UUID],
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    store_: FileStore,
) -> dict:
    """Give a waiting photo to the picked missing files: it gets what the import would have
    given it, and they go. With none picked it stays in Photos and no longer waits."""

    workspace_id = workspace.workspace_id
    photo = await _waiting_photo(db, workspace_id, media_id)
    entries = await _chosen(db, workspace_id, photo, entry_ids)
    size = (photo.width, photo.height) if photo.width and photo.height else None
    marked = any(link.get("primary") for entry in entries for link in entry.links)
    await close_clean_read_transaction(db)
    squares, files = [], {}
    if marked and size is not None:
        data = await anyio.to_thread.run_sync(store_.read, workspace_id, media_id, Variant.ORIGINAL)
        if data is not None:
            squares, files = await anyio.to_thread.run_sync(cut_squares, data, size, entries)
    unused: list[UUID] = []

    async def commit(check: CommitCheck | None) -> int:
        unused.clear()
        async with uow_factory() as uow:
            await store.lock_archive(db, workspace_id)
            await refuse_while_importing(db, workspace_id)
            current = await _waiting_photo(db, workspace_id, media_id)
            alive = await _chosen(db, workspace_id, current, entry_ids)
            # Left as uploaded by everyone, it stays what the import made: the import can
            # still be undone (``imports.changes``).
            untouched = current.updated_at == current.created_at
            stamp = current.updated_at if untouched else utc_now()
            used: set[UUID] = set()
            if alive:
                await _fill(db, workspace, current, alive)
                edits.mark_filled(current, workspace.actor_id)
                item = joined_record(alive)
                used = await link_entries(db, workspace_id, media_id, item, size, alive, squares)
            current.waiting_name = None
            current.updated_at = stamp
            flag_modified(current, "updated_at")
            unused.extend(square.id for square in squares if square.id not in used)
            await db.flush()
            if check is not None:
                await check.capture(db)
            await uow.commit()
            return len(alive)

    if files:
        attached = await store_then_commit(store_, workspace_id, files, commit, db, Portrait)
        await remove_stored(store_, workspace_id, unused)
    else:
        attached = await commit(None)
    return {"attached": attached}


async def _fill(
    db: AsyncSession, workspace: OperationContext, photo: Media, entries: list[Entry]
) -> None:
    """What the entries' records say of the photo, where nobody wrote anything meanwhile."""

    workspace_id = workspace.workspace_id
    item = joined_record(entries)
    if item.title and photo.title == media_items.title_of(photo.file_name):
        photo.title = item.title[:500]
    photo.description = photo.description or item.note
    if photo.date_sort_key is None and photo.date_phrase is None:
        for column, value in media_items.date_columns(item.date).items():
            setattr(photo, column, value)
    if photo.place_id is None:
        resolver = await Resolver.load(db, workspace_id, workspace.actor_id)
        resolver.stamp = utc_now()
        photo.place_id = await give_place(db, workspace_id, resolver, item, entries[0].import_id)
    kind = item.kind or ("scan" if only_sources(entries) else None)
    if kind and photo.content_type in decode.KIND_TYPES[kind]:
        photo.kind = kind
    await db.flush()


__all__ = ["choose", "list_waiting"]
