"""What the missing files of the imports are shown with: links to people, events, sources
and families kept as JSON (``missing_media.links``), so no foreign key clears them.
Whoever deletes one of those records calls ``forget_deleted``."""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Event, Family, MissingMedia, Person, Source

TARGETS = {"person": Person, "event": Event, "source": Source, "family": Family}
ID_BATCH = 500


def target_of(link: dict) -> tuple[str, UUID] | None:
    """What a link of a missing file names: the kind and the id."""

    kind, target_id = link.get("target"), link.get("id")
    if kind not in TARGETS or not target_id:
        return None
    try:
        return kind, UUID(str(target_id))
    except ValueError:
        return None


async def existing_targets(
    db: AsyncSession, workspace_id: UUID, pairs: Iterable[tuple[str, UUID]]
) -> set[tuple[str, UUID]]:
    wanted: dict[str, set[UUID]] = {kind: set() for kind in TARGETS}
    for kind, target_id in pairs:
        wanted[kind].add(target_id)
    found: set[tuple[str, UUID]] = set()
    for kind, model in TARGETS.items():
        ids = sorted(wanted[kind], key=str)
        for start in range(0, len(ids), ID_BATCH):
            rows = await db.execute(
                select(model.id).where(
                    model.workspace_id == workspace_id,
                    model.id.in_(ids[start : start + ID_BATCH]),
                )
            )
            found.update((kind, target_id) for target_id in rows.scalars())
    return found


async def forget_deleted(db: AsyncSession, workspace_id: UUID) -> None:
    """Take the links to what the caller's transaction just deleted out of the missing
    files. An entry keeps its path: the file it names is still missing."""

    await db.flush()
    rows = list(
        (
            await db.execute(select(MissingMedia).where(MissingMedia.workspace_id == workspace_id))
        ).scalars()
    )
    pairs = {pair for row in rows for link in row.links or [] if (pair := target_of(link))}
    if not pairs:
        return
    existing = await existing_targets(db, workspace_id, pairs)
    for row in rows:
        links = [link for link in row.links or [] if target_of(link) in existing]
        if len(links) != len(row.links or []):
            row.links = links
    await db.flush()


__all__ = ["TARGETS", "existing_targets", "forget_deleted", "target_of"]
