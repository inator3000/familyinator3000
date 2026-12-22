"""Media files an import pointed to but did not get.

Each entry keeps the file's original path and where it was shown, until a file is uploaded
for it (``attach``) or a member deletes it. A link goes with the record it names
(``archive.missing_links``).
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.archive import store
from app.application.archive.missing_links import TARGETS, existing_targets, target_of
from app.application.imports.preview import refuse_while_importing
from app.application.media import reads
from app.ports.persistence import UnitOfWorkFactory
from db.models import (
    EventParticipant,
    Family,
    MissingMedia,
)

LIST_LIMIT = 200


async def list_missing(workspace: OperationContext, db: AsyncSession) -> dict:
    workspace_id = workspace.workspace_id
    rows = list(
        (
            await db.execute(
                select(MissingMedia)
                .where(MissingMedia.workspace_id == workspace_id)
                .order_by(MissingMedia.created_at, MissingMedia.id)
                .limit(LIST_LIMIT)
            )
        ).scalars()
    )
    total = (
        await db.execute(
            select(func.count())
            .select_from(MissingMedia)
            .where(MissingMedia.workspace_id == workspace_id)
        )
    ).scalar_one()
    # Every entry's links, the ones past the list too: "Delete all" counts them.
    shown = [
        [pair for link in links or [] if (pair := target_of(link))]
        for links in (
            await db.execute(
                select(MissingMedia.links).where(MissingMedia.workspace_id == workspace_id)
            )
        ).scalars()
    ]
    existing = await existing_targets(db, workspace_id, {pair for pairs in shown for pair in pairs})
    link_total = sum(len(existing.intersection(pairs)) for pairs in shown)
    targets = await targets_of(db, workspace_id, {row.id: row.links or [] for row in rows})
    return {
        "items": [
            {
                "id": row.id,
                "import_id": row.import_id,
                "path": row.path,
                "title": row.title,
                "reason": row.reason,
                "links": len(targets.get(row.id, [])),
                "targets": targets.get(row.id, []),
            }
            for row in rows
        ],
        "total": total,
        "link_total": link_total,
    }


async def targets_of(
    db: AsyncSession, workspace_id: UUID, links_of: dict[UUID, list[dict]]
) -> dict[UUID, list[dict]]:
    """What each entry (its links by its id) is shown with that still exists: its label as a
    media link reads, and the person whose page shows it (an event's first
    principal, a family's first partner; none for a source)."""

    per_row = {
        row_id: list(dict.fromkeys(pair for link in links if (pair := target_of(link))))
        for row_id, links in links_of.items()
    }
    wanted: dict[str, set[UUID]] = {kind: set() for kind in TARGETS}
    for pairs in per_row.values():
        for kind, target_id in pairs:
            wanted[kind].add(target_id)
    existing = await existing_targets(
        db, workspace_id, {pair for pairs in per_row.values() for pair in pairs}
    )
    if not existing:
        return {}
    links = [
        SimpleNamespace(
            **{f"{column}_id": target_id if column == kind else None for column in TARGETS}
        )
        for kind, target_id in existing
    ]
    labels = await reads.target_labels(db, workspace_id, links)
    families = (
        {
            family.id: family
            for family in (
                await db.execute(
                    select(Family).where(
                        Family.workspace_id == workspace_id, Family.id.in_(wanted["family"])
                    )
                )
            ).scalars()
        }
        if wanted["family"]
        else {}
    )
    event_people: dict[UUID, UUID] = {}
    if wanted["event"]:
        principals = list(
            await db.execute(
                select(
                    EventParticipant.event_id,
                    EventParticipant.person_id,
                    EventParticipant.family_id,
                )
                .where(
                    EventParticipant.workspace_id == workspace_id,
                    EventParticipant.event_id.in_(wanted["event"]),
                    EventParticipant.role == "principal",
                )
                .order_by(EventParticipant.event_id, EventParticipant.position)
            )
        )
        couples = {family_id for _e, person_id, family_id in principals if family_id}
        couples -= set(families)
        if couples:
            families.update(
                {
                    family.id: family
                    for family in (
                        await db.execute(
                            select(Family).where(
                                Family.workspace_id == workspace_id, Family.id.in_(couples)
                            )
                        )
                    ).scalars()
                }
            )
        for event_id, person_id, family_id in principals:
            if event_id in event_people:
                continue
            page = person_id or _partner(families.get(family_id))
            if page is not None:
                event_people[event_id] = page

    def page_of(kind: str, target_id: UUID) -> UUID | None:
        if kind == "person":
            return target_id
        if kind == "event":
            return event_people.get(target_id)
        if kind == "family":
            return _partner(families.get(target_id))
        return None

    out: dict[UUID, list[dict]] = {}
    for row_id, pairs in per_row.items():
        out[row_id] = [
            {
                "kind": kind,
                "id": target_id,
                "label": labels.get((kind, target_id), ("Unknown", None))[0],
                "detail": labels.get((kind, target_id), ("Unknown", None))[1],
                "person_id": page_of(kind, target_id),
            }
            for kind, target_id in pairs
            if (kind, target_id) in existing
        ]
    return out


def _partner(family: Family | None) -> UUID | None:
    if family is None:
        return None
    return family.partner1_id or family.partner2_id


async def delete_missing(
    entry_id: UUID,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> dict:
    """Forget one missing file: the entry and where it was shown go; nothing
    else does (the people, events and sources it was shown with stay)."""

    return await _delete(workspace, db, uow_factory, entry_id)


async def delete_all_missing(
    workspace: OperationContext, db: AsyncSession, uow_factory: UnitOfWorkFactory
) -> dict:
    """Forget every missing file of the archive."""

    return await _delete(workspace, db, uow_factory, None)


async def _delete(
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    entry_id: UUID | None,
) -> dict:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        # A running import still writes and updates its entries: not now.
        await refuse_while_importing(db, workspace_id)
        statement = delete(MissingMedia).where(MissingMedia.workspace_id == workspace_id)
        if entry_id is not None:
            statement = statement.where(MissingMedia.id == entry_id)
        result = await db.execute(statement, execution_options={"synchronize_session": False})
        deleted = result.rowcount or 0
        if entry_id is not None and not deleted:
            raise errors.missing_media_not_found()
        await uow.commit()
    return {"deleted": deleted}


__all__ = ["delete_all_missing", "delete_missing", "list_missing", "targets_of"]
