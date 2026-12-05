"""Reads of media, their links, their targets' labels and portraits, shared
by the commands, the queries and the pages of people, events, sources and
families."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from uuid import UUID

from inator_backend_kit import workspace_owned_row_or_error
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.archive import store
from app.application.archive.citations import source_label
from app.application.archive.places import PlaceIndex
from app.application.archive.presenters import event_label
from app.application.media.presenters import media_ref, target_of
from app.domain import names as name_rules
from app.domain.dates import GenealogicalDate
from db.models import Event, EventParticipant, Family, Media, MediaLink, Portrait, Source


async def get_media(
    db: AsyncSession, workspace_id: UUID, media_id: UUID, path: str | None = None
) -> Media:
    return await workspace_owned_row_or_error(
        db,
        Media,
        media_id,
        workspace_id,
        error_factory=lambda _detail: errors.media_not_found(path),
        detail="Media not found",
    )


async def count_media(db: AsyncSession, workspace_id: UUID) -> int:
    return (
        await db.execute(select(func.count()).where(Media.workspace_id == workspace_id))
    ).scalar_one()


async def links_of(
    db: AsyncSession, workspace_id: UUID, media_ids: Iterable[UUID]
) -> dict[UUID, list[MediaLink]]:
    ids = set(media_ids)
    found: dict[UUID, list[MediaLink]] = defaultdict(list)
    if not ids:
        return found
    for link in (
        await db.execute(
            select(MediaLink).where(
                MediaLink.workspace_id == workspace_id, MediaLink.media_id.in_(ids)
            )
        )
    ).scalars():
        found[link.media_id].append(link)
    return found


async def portraits_of_media(
    db: AsyncSession, workspace_id: UUID, media_ids: Iterable[UUID]
) -> dict[UUID, list[Portrait]]:
    ids = set(media_ids)
    found: dict[UUID, list[Portrait]] = defaultdict(list)
    if not ids:
        return found
    for portrait in (
        await db.execute(
            select(Portrait)
            .where(Portrait.workspace_id == workspace_id, Portrait.media_id.in_(ids))
            .order_by(Portrait.created_at, Portrait.id)
        )
    ).scalars():
        found[portrait.media_id].append(portrait)
    return found


async def portrait_ids(
    db: AsyncSession,
    workspace_id: UUID,
    *,
    person_ids: Iterable[UUID] = (),
    media_ids: Iterable[UUID] = (),
    link_ids: Iterable[UUID] = (),
) -> list[UUID]:
    """The portraits a delete of these people, media or links takes with it
    (read before the delete: their squares are removed from disk after it)."""

    clauses = []
    for column, values in (
        (Portrait.person_id, set(person_ids)),
        (Portrait.media_id, set(media_ids)),
        (Portrait.link_id, set(link_ids)),
    ):
        if values:
            clauses.append(column.in_(values))
    found: list[UUID] = []
    for clause in clauses:
        found.extend(
            (
                await db.execute(
                    select(Portrait.id).where(Portrait.workspace_id == workspace_id, clause)
                )
            ).scalars()
        )
    return list(dict.fromkeys(found))


async def photo_dates(
    db: AsyncSession, workspace_id: UUID, person_ids: Iterable[UUID] | None = None
) -> dict[UUID, list[GenealogicalDate | None]]:
    """The dates of the photos and scans linked to each person (None: undated), for the
    research's Photo gap; documents show nobody. ``person_ids`` None: everyone."""

    statement = (
        select(MediaLink.person_id, Media)
        .join(
            Media,
            (Media.id == MediaLink.media_id) & (Media.workspace_id == MediaLink.workspace_id),
        )
        .where(
            MediaLink.workspace_id == workspace_id,
            MediaLink.person_id.is_not(None),
            Media.kind != "document",
        )
    )
    if person_ids is not None:
        ids = set(person_ids)
        if not ids:
            return {}
        statement = statement.where(MediaLink.person_id.in_(ids))
    found: dict[UUID, list[GenealogicalDate | None]] = defaultdict(list)
    for person_id, media in await db.execute(statement):
        found[person_id].append(store.event_date(media))  # type: ignore[arg-type]
    return found


async def portraits_by_person(db: AsyncSession, workspace_id: UUID) -> dict[UUID, Portrait]:
    """Every portrait of the workspace (one per person)."""

    return {
        portrait.person_id: portrait
        for portrait in (
            await db.execute(select(Portrait).where(Portrait.workspace_id == workspace_id))
        ).scalars()
    }


async def target_labels(
    db: AsyncSession, workspace_id: UUID, links: Iterable[MediaLink]
) -> dict[tuple[str, UUID], tuple[str, str | None]]:
    """What a link's chip reads: a person's name, an event's type and date
    (its principals beside), a source's number and title, a family's partners."""

    wanted: dict[str, set[UUID]] = defaultdict(set)
    for link in links:
        kind, target_id = target_of(link)
        wanted[kind].add(target_id)
    if not wanted:
        return {}
    labels: dict[tuple[str, UUID], tuple[str, str | None]] = {}
    families: dict[UUID, Family] = {}
    if wanted["family"]:
        families = {
            family.id: family
            for family in (
                await db.execute(
                    select(Family).where(
                        Family.workspace_id == workspace_id, Family.id.in_(wanted["family"])
                    )
                )
            ).scalars()
        }
    principals: dict[UUID, list[tuple[UUID | None, UUID | None]]] = defaultdict(list)
    events: dict[UUID, Event] = {}
    if wanted["event"]:
        events = {
            event.id: event
            for event in (
                await db.execute(
                    select(Event).where(
                        Event.workspace_id == workspace_id, Event.id.in_(wanted["event"])
                    )
                )
            ).scalars()
        }
        for event_id, person_id, family_id in await db.execute(
            select(
                EventParticipant.event_id, EventParticipant.person_id, EventParticipant.family_id
            )
            .where(
                EventParticipant.workspace_id == workspace_id,
                EventParticipant.event_id.in_(wanted["event"]),
                EventParticipant.role == "principal",
            )
            .order_by(EventParticipant.event_id, EventParticipant.position)
        ):
            principals[event_id].append((person_id, family_id))
    extra_families = {
        family_id
        for members in principals.values()
        for _person, family_id in members
        if family_id is not None and family_id not in families
    }
    if extra_families:
        families.update(
            {
                family.id: family
                for family in (
                    await db.execute(
                        select(Family).where(
                            Family.workspace_id == workspace_id, Family.id.in_(extra_families)
                        )
                    )
                ).scalars()
            }
        )
    people = set(wanted["person"])
    for family in families.values():
        people.update(pid for pid in (family.partner1_id, family.partner2_id) if pid)
    people.update(pid for members in principals.values() for pid, _family in members if pid)
    names = await store.load_names(db, workspace_id, people)

    def person_name(person_id: UUID) -> str:
        found = names.get(person_id, [])
        if not found:
            return "Unknown"
        first = found[0]
        return name_rules.full_name(first.given, first.patronymic, first.surname, first.suffix)

    def family_name(family: Family | None) -> str:
        partners = (
            [pid for pid in (family.partner1_id, family.partner2_id) if pid] if family else []
        )
        return " & ".join(person_name(pid) for pid in partners) or "Unknown parents"

    for person_id in wanted["person"]:
        labels[("person", person_id)] = (person_name(person_id), None)
    for family_id in wanted["family"]:
        labels[("family", family_id)] = (family_name(families.get(family_id)), None)
    for event_id, event in events.items():
        value = store.event_date(event)
        label = event_label(event)
        who = []
        for person_id, family_id in principals.get(event_id, []):
            if person_id is not None:
                who.append(person_name(person_id))
            else:
                who.append(family_name(families.get(family_id)))  # type: ignore[arg-type]
        labels[("event", event_id)] = (
            f"{label} · {value.display}" if value is not None else label,
            ", ".join(who) or None,
        )
    if wanted["source"]:
        for source in (
            await db.execute(
                select(Source).where(
                    Source.workspace_id == workspace_id, Source.id.in_(wanted["source"])
                )
            )
        ).scalars():
            labels[("source", source.id)] = (f"{source_label(source)} · {source.title}", None)
    return labels


class MediaRefs:
    """The media of people, events, sources and families, in each target's
    order, for the pages that show them."""

    def __init__(self, by_target: dict[tuple[str, UUID], list[dict]]) -> None:
        self.by_target = by_target

    def of(self, kind: str, target_id: UUID) -> list[dict]:
        return self.by_target.get((kind, target_id), [])


async def load_refs(
    db: AsyncSession,
    workspace_id: UUID,
    places: PlaceIndex,
    *,
    person_ids: Iterable[UUID] = (),
    event_ids: Iterable[UUID] = (),
    source_ids: Iterable[UUID] = (),
    family_ids: Iterable[UUID] = (),
) -> MediaRefs:
    clauses = []
    for column, values in (
        (MediaLink.person_id, set(person_ids)),
        (MediaLink.event_id, set(event_ids)),
        (MediaLink.source_id, set(source_ids)),
        (MediaLink.family_id, set(family_ids)),
    ):
        if values:
            clauses.append(column.in_(values))
    by_target: dict[tuple[str, UUID], list[tuple[tuple, dict]]] = defaultdict(list)
    for clause in clauses:
        for link, media in await db.execute(
            select(MediaLink, Media)
            .join(
                Media,
                (Media.id == MediaLink.media_id) & (Media.workspace_id == MediaLink.workspace_id),
            )
            .where(MediaLink.workspace_id == workspace_id, clause)
        ):
            key = target_of(link)
            by_target[key].append(((link.position, str(link.id)), media_ref(media, link, places)))
    return MediaRefs(
        {
            key: [ref for _order, ref in sorted(items, key=lambda item: item[0])]
            for key, items in by_target.items()
        }
    )
