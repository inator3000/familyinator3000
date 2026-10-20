"""Links of media to people, events, sources and families, and their order
within each target (positions 0, 1, … without gaps)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.archive import store
from app.application.media.presenters import is_image, target_of
from app.application.sources import writes as source_writes
from app.contracts.media import BoxIn, MediaLinkIn
from db.models import Media, MediaLink


def _join(path: str, field: str) -> str:
    return f"{path}.{field}" if path else field


def target_from(payload: MediaLinkIn) -> tuple[str, UUID]:
    for kind in ("person", "event", "source", "family"):
        value = getattr(payload, f"{kind}_id")
        if value is not None:
            return kind, value
    raise AssertionError("MediaLinkIn names exactly one target")


async def check_target(
    db: AsyncSession, workspace_id: UUID, kind: str, target_id: UUID, path: str
) -> None:
    """The target is of this workspace; another workspace's id is a 404 that
    names the field."""

    if kind == "person":
        await store.check_people(db, workspace_id, [(target_id, path)])
    elif kind == "event":
        await store.get_event(db, workspace_id, target_id, path)
    elif kind == "source":
        await source_writes.get_source(db, workspace_id, target_id, path)
    else:
        await store.check_families(db, workspace_id, [(target_id, path)])


async def target_links(
    db: AsyncSession, workspace_id: UUID, kind: str, target_id: UUID
) -> list[MediaLink]:
    column = getattr(MediaLink, f"{kind}_id")
    return list(
        (
            await db.execute(
                select(MediaLink)
                .where(MediaLink.workspace_id == workspace_id, column == target_id)
                .order_by(MediaLink.position, MediaLink.id)
            )
        ).scalars()
    )


def _renumber(links: list[MediaLink]) -> None:
    for position, link in enumerate(links):
        if link.position != position:
            link.position = position


def write_region(link: MediaLink, media: Media, region: BoxIn | None, path: str) -> None:
    if region is not None and not is_image(media):
        raise errors.region_needs_image(path)
    for part in ("x", "y", "w", "h"):
        setattr(link, f"region_{part}", getattr(region, part) if region else None)


async def add_link(
    db: AsyncSession, workspace_id: UUID, media: Media, payload: MediaLinkIn, path: str = ""
) -> MediaLink:
    """Link the media to its target at ``position`` (default: the end).
    Callers hold the archive lock."""

    kind, target_id = target_from(payload)
    field = _join(path, f"{kind}_id")
    await check_target(db, workspace_id, kind, target_id, field)
    links = await target_links(db, workspace_id, kind, target_id)
    existing = next((link for link in links if link.media_id == media.id), None)
    if existing is not None:
        raise errors.media_link_duplicate(existing.id, field)
    link = MediaLink(workspace_id=workspace_id, media_id=media.id, position=len(links))
    setattr(link, f"{kind}_id", target_id)
    write_region(link, media, payload.region, _join(path, "region"))
    db.add(link)
    position = len(links) if payload.position is None else min(payload.position, len(links))
    links.insert(position, link)
    _renumber(links)
    await db.flush()
    return link


async def move_link(db: AsyncSession, workspace_id: UUID, link: MediaLink, position: int) -> None:
    kind, target_id = target_of(link)
    links = [other for other in await target_links(db, workspace_id, kind, target_id)]
    links.remove(link)
    links.insert(min(position, len(links)), link)
    _renumber(links)
    await db.flush()


async def drop_link(db: AsyncSession, workspace_id: UUID, link: MediaLink) -> None:
    kind, target_id = target_of(link)
    await db.delete(link)
    await db.flush()
    _renumber(await target_links(db, workspace_id, kind, target_id))
    await db.flush()


async def renumber_targets(
    db: AsyncSession, workspace_id: UUID, targets: set[tuple[str, UUID]]
) -> None:
    """Close the gaps a deleted media item left in its targets' orders."""

    for kind, target_id in targets:
        _renumber(await target_links(db, workspace_id, kind, target_id))
    await db.flush()
