"""Uploading, editing and deleting media, their links and portraits.

The order of an upload keeps the database and the disk consistent
(thinginator3000's file store):

1. ``admit_upload`` answers what it can before the body is read (the media
   limit, the disk reserve) and closes the read transaction, so no
   transaction stays open while a slow client sends its files;
2. every file is checked by its bytes and decoded before anything is
   stored; one refused file refuses the upload (``params.path`` names it);
3. the files are written (atomically), then the rows commit under the
   archive lock. If that transaction fails, the files written in step 3 are
   removed again: no orphan stays on disk.

Removals run the other way round: the rows go first, the files once that has
committed (a failed unlink leaves an unreferenced file, never a dangling row).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from uuid import UUID

import anyio
from inator_backend_kit import close_clean_read_transaction, uuid7
from inator_backend_kit.context import OperationContext
from inator_backend_kit.errors import InvalidInputError
from inator_backend_kit.file_storage import CommitCheck
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.archive import store
from app.application.media import decode, links, queries, reads
from app.application.media.cleanup import remove_stored, store_then_commit
from app.application.media.presenters import is_image, portrait_out, target_of
from app.application.places import writes as place_writes
from app.contracts.media import (
    MediaDeletedOut,
    MediaKind,
    MediaLinkIn,
    MediaLinkPatch,
    MediaOut,
    MediaPatch,
    MediaUploadOut,
    PortraitDeletedOut,
    PortraitIn,
    PortraitOut,
)
from app.ports.files import FileLimits, FileStore, Variant
from app.ports.persistence import UnitOfWorkFactory
from db.models import Media, MediaLink, Portrait, utc_now

# The smallest crop a portrait is cut from, in pixels of the photo (the crop
# editor's own minimum is 24).
PORTRAIT_MIN_SIDE = 16


@dataclass(frozen=True)
class Upload:
    file_name: str | None
    data: bytes


@dataclass(frozen=True)
class UploadMeta:
    """The text fields beside the files: their kind, a title for a single
    file, and an optional target every file is linked to."""

    kind: MediaKind
    title: str | None
    link: MediaLinkIn | None
    place_id: UUID | None = None


async def admit_upload(
    workspace: OperationContext, db: AsyncSession, store_: FileStore, limits: FileLimits
) -> None:
    """Refuse an upload before its body is read: the archive's media limit
    reached (409), the disk below its reserve (507)."""

    if await reads.count_media(db, workspace.workspace_id) >= limits.media_max:
        raise errors.media_limit(limits.media_max)
    store_.check_free_space()
    await close_clean_read_transaction(db)


def _title(meta: UploadMeta, upload: Upload, count: int) -> str:
    if meta.title and count == 1:
        return meta.title
    return decode.title_from_name(upload.file_name)[:500] or meta.kind.value.capitalize()


def _classify(uploads: list[Upload], kind: str) -> list[decode.Stored]:
    stored = []
    for index, upload in enumerate(uploads):
        try:
            stored.append(decode.classify(upload.data, kind))
        except InvalidInputError as error:
            if error.code == errors.FILE_UNSUPPORTED:
                raise errors.unsupported_file(index) from error
            raise
    return stored


async def upload_media(
    uploads: list[Upload],
    meta: UploadMeta,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    store_: FileStore,
    limits: FileLimits,
) -> MediaUploadOut:
    workspace_id = workspace.workspace_id
    processed = await anyio.to_thread.run_sync(_classify, uploads, meta.kind.value)
    ids = [uuid7() for _ in uploads]
    files: dict[UUID, dict[Variant, bytes]] = {}
    for file_id, upload, stored in zip(ids, uploads, processed, strict=True):
        contents = {Variant.ORIGINAL: upload.data}
        if stored.picture is not None:
            contents[Variant.THUMBNAIL] = stored.picture.thumbnail
            contents[Variant.PREVIEW] = stored.picture.preview
        files[file_id] = contents

    async def commit(check: CommitCheck) -> MediaUploadOut:
        async with uow_factory() as uow:
            await store.lock_archive(db, workspace_id)
            if await reads.count_media(db, workspace_id) + len(uploads) > limits.media_max:
                raise errors.media_limit(limits.media_max)
            await place_writes.check_place(db, workspace_id, meta.place_id)
            rows = []
            for file_id, upload, stored in zip(ids, uploads, processed, strict=True):
                picture = stored.picture
                media = Media(
                    id=file_id,
                    workspace_id=workspace_id,
                    kind=meta.kind.value,
                    title=_title(meta, upload, len(uploads)),
                    file_name=decode.clean_name(upload.file_name, meta.kind.value),
                    content_type=stored.content_type,
                    size_bytes=len(upload.data),
                    sha256=decode.sha256(upload.data),
                    width=picture.width if picture else None,
                    height=picture.height if picture else None,
                    **decode.location_columns(stored),
                    place_id=meta.place_id,
                    created_by_id=workspace.actor_id,
                    updated_by_id=workspace.actor_id,
                )
                db.add(media)
                rows.append(media)
            await db.flush()
            if meta.link is not None:
                for media in rows:
                    await links.add_link(db, workspace_id, media, meta.link)
            result = MediaUploadOut.model_validate(
                {"items": await queries.media_pages(db, workspace_id, rows)}
            )
            await check.capture(db)
            await uow.commit()
            return result

    return await store_then_commit(store_, workspace_id, files, commit, db, Media)


async def update_media(
    media_id: UUID,
    payload: MediaPatch,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> MediaOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        media = await reads.get_media(db, workspace_id, media_id)
        fields = payload.model_dump(exclude_unset=True)
        if "title" in fields:
            media.title = payload.title  # type: ignore[assignment]
        if "kind" in fields and payload.kind is not None:
            if media.content_type not in decode.KIND_TYPES[payload.kind.value]:
                raise errors.unsupported_kind()
            media.kind = payload.kind.value
        if "description" in fields:
            media.description = payload.description
        if "place_id" in fields:
            await place_writes.check_place(db, workspace_id, payload.place_id)
            media.place_id = payload.place_id
        if "date" in fields:
            store.write_date(media, payload.date.value() if payload.date else None)  # type: ignore[arg-type]
        media.updated_at = utc_now()
        media.updated_by_id = workspace.actor_id
        await db.flush()
        result = MediaOut.model_validate(await queries.media_page(db, workspace_id, media))
        await uow.commit()
        return result


async def delete_media(
    media_id: UUID,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    store_: FileStore,
) -> MediaDeletedOut:
    """The media goes with its links and the portraits cut from it (those
    people fall back to the placeholder), then its files."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        media = await reads.get_media(db, workspace_id, media_id)
        found = (await reads.links_of(db, workspace_id, [media.id])).get(media.id, [])
        portraits = await reads.portrait_ids(db, workspace_id, media_ids=[media.id])
        targets = {target_of(link) for link in found}
        await db.delete(media)
        await db.flush()
        await links.renumber_targets(db, workspace_id, targets)
        await store.touch_people(
            db, workspace_id, {target_id for kind, target_id in targets if kind == "person"}
        )
        await uow.commit()
    await remove_stored(store_, workspace_id, [media_id, *portraits])
    return MediaDeletedOut(ok=True, links=len(found), portraits=len(portraits))


# -- links -----------------------------------------------------------------------


async def _owned_link(
    db: AsyncSession, workspace_id: UUID, media: Media, link_id: UUID
) -> MediaLink:
    link = (
        await db.execute(
            select(MediaLink).where(
                MediaLink.workspace_id == workspace_id,
                MediaLink.media_id == media.id,
                MediaLink.id == link_id,
            )
        )
    ).scalar_one_or_none()
    if link is None:
        raise errors.media_link_not_found()
    return link


async def _touch_target(db: AsyncSession, workspace_id: UUID, link: MediaLink) -> None:
    kind, target_id = target_of(link)
    if kind == "person":
        await store.touch_people(db, workspace_id, {target_id})


async def add_link(
    media_id: UUID,
    payload: MediaLinkIn,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> MediaOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        media = await reads.get_media(db, workspace_id, media_id)
        link = await links.add_link(db, workspace_id, media, payload)
        await _touch_target(db, workspace_id, link)
        result = MediaOut.model_validate(await queries.media_page(db, workspace_id, media))
        await uow.commit()
        return result


async def update_link(
    media_id: UUID,
    link_id: UUID,
    payload: MediaLinkPatch,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> MediaOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        media = await reads.get_media(db, workspace_id, media_id)
        link = await _owned_link(db, workspace_id, media, link_id)
        fields = payload.model_dump(exclude_unset=True)
        if "region" in fields:
            if payload.region is not None and link.person_id is None:
                raise errors.region_needs_person()
            links.write_region(link, media, payload.region, "region")
        if payload.position is not None:
            await links.move_link(db, workspace_id, link, payload.position)
        await _touch_target(db, workspace_id, link)
        await db.flush()
        result = MediaOut.model_validate(await queries.media_page(db, workspace_id, media))
        await uow.commit()
        return result


async def delete_link(
    media_id: UUID,
    link_id: UUID,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    store_: FileStore,
) -> MediaOut:
    """The media stays; a portrait the person had from it goes."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        media = await reads.get_media(db, workspace_id, media_id)
        link = await _owned_link(db, workspace_id, media, link_id)
        portraits = await reads.portrait_ids(db, workspace_id, link_ids=[link.id])
        await _touch_target(db, workspace_id, link)
        await links.drop_link(db, workspace_id, link)
        result = MediaOut.model_validate(await queries.media_page(db, workspace_id, media))
        await uow.commit()
    await remove_stored(store_, workspace_id, portraits)
    return result


# -- portraits -------------------------------------------------------------------


def _check_square(media: Media, payload: PortraitIn) -> None:
    """The crop is a square in pixels (to a pixel or 1 %) of at least 16 px."""

    assert media.width is not None and media.height is not None
    crop = payload.crop
    across, down = crop.w * media.width, crop.h * media.height
    if not math.isclose(across, down, rel_tol=0.01, abs_tol=2.0):
        raise errors.portrait_not_square()
    if min(across, down) < PORTRAIT_MIN_SIDE:
        raise errors.portrait_too_small(PORTRAIT_MIN_SIDE)


async def set_portrait(
    person_id: UUID,
    payload: PortraitIn,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    store_: FileStore,
) -> PortraitOut:
    """Cut the person's portrait from one of their linked images and render
    its square; a previous portrait is replaced (and its square removed)."""

    workspace_id = workspace.workspace_id
    await store.get_person(db, workspace_id, person_id)
    media = await reads.get_media(db, workspace_id, payload.media_id, "media_id")
    link = (
        await db.execute(
            select(MediaLink).where(
                MediaLink.workspace_id == workspace_id,
                MediaLink.media_id == media.id,
                MediaLink.person_id == person_id,
            )
        )
    ).scalar_one_or_none()
    if link is None:
        raise errors.portrait_not_linked()
    if not is_image(media):
        raise errors.portrait_not_an_image()
    _check_square(media, payload)
    link_id, image_id = link.id, media.id
    store_.check_free_space()
    await close_clean_read_transaction(db)
    original = await anyio.to_thread.run_sync(store_.read, workspace_id, image_id, Variant.ORIGINAL)
    if original is None:
        raise errors.media_file_not_found()
    crop = payload.crop
    square = await anyio.to_thread.run_sync(
        decode.portrait, original, decode.Box(crop.x, crop.y, crop.w, crop.h)
    )
    portrait_id = uuid7()
    replaced: list[UUID] = []

    async def commit(check: CommitCheck) -> PortraitOut:
        async with uow_factory() as uow:
            await store.lock_archive(db, workspace_id)
            await store.get_person(db, workspace_id, person_id)
            current = (
                await db.execute(
                    select(MediaLink.id).where(
                        MediaLink.workspace_id == workspace_id, MediaLink.id == link_id
                    )
                )
            ).scalar_one_or_none()
            if current is None:  # unlinked while the square was rendered
                raise errors.portrait_not_linked()
            old = (
                await db.execute(
                    select(Portrait).where(
                        Portrait.workspace_id == workspace_id, Portrait.person_id == person_id
                    )
                )
            ).scalar_one_or_none()
            if old is not None:
                replaced.append(old.id)
                await db.delete(old)
                await db.flush()
            portrait = Portrait(
                id=portrait_id,
                workspace_id=workspace_id,
                person_id=person_id,
                media_id=image_id,
                link_id=link_id,
                crop_x=crop.x,
                crop_y=crop.y,
                crop_w=crop.w,
                crop_h=crop.h,
            )
            db.add(portrait)
            await store.touch_people(db, workspace_id, {person_id})
            await db.flush()
            result = PortraitOut.model_validate(portrait_out(portrait))
            await check.capture(db)
            await uow.commit()
            return result

    result = await store_then_commit(
        store_, workspace_id, {portrait_id: {Variant.PORTRAIT: square}}, commit, db, Portrait
    )
    await remove_stored(store_, workspace_id, replaced)
    return result


async def delete_portrait(
    person_id: UUID,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    store_: FileStore,
) -> PortraitDeletedOut:
    """The person falls back to the placeholder; the photo and its link stay."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        await store.get_person(db, workspace_id, person_id)
        old = (
            await db.execute(
                select(Portrait).where(
                    Portrait.workspace_id == workspace_id, Portrait.person_id == person_id
                )
            )
        ).scalar_one_or_none()
        if old is None:
            raise errors.portrait_not_found()
        removed = old.id
        await db.delete(old)
        await store.touch_people(db, workspace_id, {person_id})
        await db.flush()
        await uow.commit()
    await remove_stored(store_, workspace_id, [removed])
    return PortraitDeletedOut(ok=True)
