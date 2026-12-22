"""The gallery, a media item with its links, and authenticated file reads."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from uuid import UUID

import anyio
from inator_backend_kit import close_clean_read_transaction
from inator_backend_kit.context import OperationContext
from inator_backend_kit.file_storage import StoredObject
from inator_backend_kit.pagination import CursorCodec
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import clock, errors
from app.application.archive import store
from app.application.archive.places import load_places
from app.application.media import decode, reads
from app.application.media.presenters import is_image, media_out, media_summary
from app.contracts.media import MediaKind, MediaOut, MediaPageOut, MediaSort
from app.domain import names as name_rules
from app.ports.files import FileStore, Variant
from db.models import Media, MediaLink, Portrait

MEDIA_CURSORS = {
    MediaSort.DATE: CursorCodec(
        namespace="familyinator.media", sort="date", key_types=(int, int, str, UUID)
    ),
    MediaSort.RECENT: CursorCodec(
        namespace="familyinator.media", sort="recent", key_types=(int, UUID)
    ),
}
_UNDATED = 2**31


@dataclass(frozen=True)
class StoredFile:
    """A stored variant opened for its download (the response closes it);
    ``version`` names its bytes: they never change while it stays the same."""

    stored: StoredObject
    content_type: str
    file_name: str
    version: str


async def media_pages(db: AsyncSession, workspace_id: UUID, rows: list[Media]) -> list[dict]:
    places = await load_places(db, workspace_id, clock.today())
    found = await reads.links_of(db, workspace_id, (media.id for media in rows))
    labels = await reads.target_labels(db, workspace_id, (l for v in found.values() for l in v))
    portraits = await reads.portraits_of_media(db, workspace_id, (media.id for media in rows))
    return [
        media_out(media, found.get(media.id, []), labels, places, portraits.get(media.id, []))
        for media in rows
    ]


async def media_page(db: AsyncSession, workspace_id: UUID, media: Media) -> dict:
    return (await media_pages(db, workspace_id, [media]))[0]


async def get_media(media_id: UUID, workspace: OperationContext, db: AsyncSession) -> MediaOut:
    media = await reads.get_media(db, workspace.workspace_id, media_id)
    return MediaOut.model_validate(await media_page(db, workspace.workspace_id, media))


def _sort_key(sort: MediaSort, media: Media) -> tuple:
    if sort is MediaSort.RECENT:
        # Newest first: the negated upload time in microseconds.
        stamp = media.created_at
        return (-int(stamp.timestamp() * 1_000_000), media.id)
    return (
        media.date_sort_key if media.date_sort_key is not None else _UNDATED,
        int(media.created_at.timestamp() * 1_000_000),
        media.title.casefold(),
        media.id,
    )


def _comparable(key: tuple) -> tuple:
    return tuple(str(part) if isinstance(part, UUID) else part for part in key)


async def list_media(
    *,
    q: str | None,
    kind: MediaKind | None,
    person_id: UUID | None,
    event_id: UUID | None,
    source_id: UUID | None,
    family_id: UUID | None,
    place_id: UUID | None,
    place_inside: bool,
    year_from: int | None,
    year_to: int | None,
    unlinked: bool,
    sort: MediaSort,
    limit: int,
    cursor: str | None,
    workspace: OperationContext,
    db: AsyncSession,
) -> MediaPageOut:
    """The filters run in SQL, the order and the cursor over what is left
    (one family archive's media)."""

    workspace_id = workspace.workspace_id
    if place_id is not None:
        place_id = await store.read_as(db, workspace_id, "place", place_id)
    codec = MEDIA_CURSORS[sort]
    query = {
        "q": q,
        "kind": kind.value if kind else None,
        "person_id": str(person_id) if person_id else None,
        "event_id": str(event_id) if event_id else None,
        "source_id": str(source_id) if source_id else None,
        "family_id": str(family_id) if family_id else None,
        "place_id": str(place_id) if place_id else None,
        "place_inside": place_inside,
        "year_from": year_from,
        "year_to": year_to,
        "unlinked": unlinked,
    }
    after = codec.decode(cursor, query=query) if cursor else None
    statement = select(Media).where(Media.workspace_id == workspace_id)
    if kind is not None:
        statement = statement.where(Media.kind == kind.value)
    places = await load_places(db, workspace_id, clock.today())
    if place_id is not None:
        # A village's own photos, or with place_inside also those of its streets and houses.
        here = places.within(place_id) if place_inside and place_id in places else {place_id}
        statement = statement.where(Media.place_id.in_(here))
    for column, value in (
        (MediaLink.person_id, person_id),
        (MediaLink.event_id, event_id),
        (MediaLink.source_id, source_id),
        (MediaLink.family_id, family_id),
    ):
        if value is not None:
            statement = statement.where(
                exists().where(
                    MediaLink.workspace_id == workspace_id,
                    MediaLink.media_id == Media.id,
                    column == value,
                )
            )
    if unlinked:
        statement = statement.where(
            ~exists().where(MediaLink.workspace_id == workspace_id, MediaLink.media_id == Media.id)
        )
    # A year range keeps the media whose date sorts in it ("abt. 1953" in
    # 1953, "1940-1950" in 1940); undated media never.
    if year_from is not None:
        statement = statement.where(Media.date_sort_key >= date(year_from, 1, 1).toordinal() * 10)
    if year_to is not None:
        statement = statement.where(
            Media.date_sort_key < date(year_to, 12, 31).toordinal() * 10 + 10
        )
    rows = list((await db.execute(statement)).scalars())
    words = [name_rules.search_forms(word) for word in (q or "").split()]
    words = [forms for forms in words if forms]
    if words:
        keys = {
            media.id: name_rules.search_key((media.title, media.description, media.file_name))
            for media in rows
        }
        rows = [
            media
            for media in rows
            if all(any(form in keys[media.id] for form in forms) for forms in words)
        ]
    keyed = sorted(
        ((_comparable(_sort_key(sort, media)), media) for media in rows), key=lambda item: item[0]
    )
    total = len(keyed)
    if after is not None:
        mark = _comparable(tuple(after))
        keyed = [item for item in keyed if item[0] > mark]
    page = [media for _key, media in keyed[:limit]]
    has_more = len(keyed) > limit
    next_cursor = codec.encode(*_sort_key(sort, page[-1]), query=query) if has_more else None
    found = await reads.links_of(db, workspace_id, (media.id for media in page))
    labels = await reads.target_labels(db, workspace_id, (l for v in found.values() for l in v))
    return MediaPageOut.model_validate(
        {
            "items": [media_summary(m, found.get(m.id, []), labels, places) for m in page],
            "next_cursor": next_cursor,
            "has_more": has_more,
            "total": total,
        }
    )


async def read_file(
    media_id: UUID,
    variant: Variant,
    workspace: OperationContext,
    db: AsyncSession,
    store: FileStore,
) -> StoredFile:
    """A stored file of a media item in this workspace; another workspace's
    is a 404, and so is a thumbnail or preview of a PDF or text."""

    workspace_id = workspace.workspace_id
    media = await reads.get_media(db, workspace_id, media_id)
    if variant is not Variant.ORIGINAL and not is_image(media):
        raise errors.media_file_not_found()
    stored = await anyio.to_thread.run_sync(store.open, workspace_id, media.id, variant)
    if stored is None:
        raise errors.media_file_not_found()
    # A media id's variants are written once, with the upload whose digest it keeps.
    version = f"{media.sha256}:{variant.value}"
    if variant is Variant.ORIGINAL:
        found = StoredFile(
            stored,
            media.content_type,
            decode.download_name(media.file_name, media.content_type),
            version,
        )
    else:
        stem = media.file_name.rsplit(".", 1)[0] if "." in media.file_name else media.file_name
        found = StoredFile(stored, decode.VARIANT_TYPE, f"{stem}-{variant.value}.webp", version)
    return await _released(db, found)


async def read_portrait(
    portrait_id: UUID, workspace: OperationContext, db: AsyncSession, store: FileStore
) -> StoredFile:
    workspace_id = workspace.workspace_id
    portrait = (
        await db.execute(
            select(Portrait).where(
                Portrait.workspace_id == workspace_id, Portrait.id == portrait_id
            )
        )
    ).scalar_one_or_none()
    if portrait is None:
        raise errors.portrait_not_found()
    stored = await anyio.to_thread.run_sync(store.open, workspace_id, portrait.id, Variant.PORTRAIT)
    if stored is None:
        raise errors.portrait_not_found()
    # A new crop is a new portrait id: an id's square never changes.
    found = StoredFile(stored, decode.VARIANT_TYPE, "portrait.webp", f"{portrait.id}:portrait")
    return await _released(db, found)


async def _released(db: AsyncSession, found: StoredFile) -> StoredFile:
    """``found`` once the request's read transaction is released: the bytes
    stream after this returns, so no transaction waits on a slow client. It is
    built first, since the rollback expires the rows it is made from."""

    try:
        await close_clean_read_transaction(db)
    except BaseException:
        found.stored.close()
        raise
    return found
