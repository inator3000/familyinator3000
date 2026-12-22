"""The places list and a place's page."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from inator_backend_kit.context import OperationContext
from inator_backend_kit.pagination import CursorCodec
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import clock
from app.application.archive import store, views
from app.application.archive.citations import source_ref
from app.application.archive.places import PlaceIndex, load_places
from app.application.archive.presenters import date_out
from app.application.places import writes
from app.contracts.place_refs import PlaceType
from app.contracts.places import PlaceCoordinates, PlaceOut, PlacePageOut, PlaceSort
from app.domain import names as name_rules
from app.domain import places as place_rules
from app.domain.graph import FamilyGraph
from db.models import Event, EventParticipant, Place, Repository, Source

PLACE_CURSORS = {
    PlaceSort.NAME: CursorCodec(
        namespace="familyinator.places", sort="name", key_types=(str, UUID)
    ),
    PlaceSort.PEOPLE: CursorCodec(
        namespace="familyinator.places", sort="people", key_types=(int, str, UUID)
    ),
}
_BIRTH, _MARRIAGE, _DEATH = ("birth",), ("marriage",), ("death",)


@dataclass
class Usage:
    """The workspace's principal parts in events, by the event's place."""

    events: dict[UUID, list[store.Participation]] = field(default_factory=lambda: defaultdict(list))

    def people(self, item: store.Participation, graph: FamilyGraph) -> list[UUID]:
        if item.participant.person_id is not None:
            return [item.participant.person_id]
        family = graph.families.get(item.participant.family_id)  # type: ignore[arg-type]
        return list(family.partners) if family else []

    def counts(self, place_ids: set[UUID], graph: FamilyGraph) -> tuple[int, int]:
        items = [item for pid in place_ids for item in self.events.get(pid, [])]
        people = {person for item in items for person in self.people(item, graph)}
        return len({item.event.id for item in items}), len(people)


async def load_usage(db: AsyncSession, workspace_id: UUID) -> Usage:
    usage = Usage()
    rows = await db.execute(
        select(Event, EventParticipant)
        .join(
            EventParticipant,
            (EventParticipant.event_id == Event.id)
            & (EventParticipant.workspace_id == Event.workspace_id),
        )
        .where(
            Event.workspace_id == workspace_id,
            Event.place_id.is_not(None),
            EventParticipant.role == "principal",
        )
        # An event's principals in their recorded order (the sort below keeps it).
        .order_by(EventParticipant.position)
        .execution_options(populate_existing=True)
    )
    for event, participant in rows:
        usage.events[event.place_id].append(store.Participation(event, participant))
    for items in usage.events.values():
        items.sort(key=store.event_order)
    return usage


def _name_order(name: place_rules.Name) -> tuple:
    return (name.earliest is not None, name.earliest or date.min, name.position)


def other_names(index: PlaceIndex, place_id: UUID) -> list[str]:
    node = index.places.nodes[place_id]
    current = index.name(place_id)
    found: list[str] = []
    for name in sorted(node.names, key=_name_order):
        if name.name != current and name.name not in found:
            found.append(name.name)
    return found


def summary(index: PlaceIndex, place_id: UUID, usage: Usage, graph: FamilyGraph) -> dict:
    events, people = usage.counts(index.within(place_id), graph)
    return {
        **index.ref(place_id),
        "other_names": other_names(index, place_id),
        "events": events,
        "people": people,
        "children": len({child for child, _link in index.places.children(place_id)}),
    }


def _sort_key(sort: PlaceSort, item: dict) -> tuple:
    name = name_rules.sort_key(item["name"])
    if sort is PlaceSort.PEOPLE:
        return (-item["people"], name, item["id"])
    return (name, item["id"])


def _comparable(key: tuple) -> tuple:
    return tuple(str(part) if isinstance(part, UUID) else part for part in key)


def has_coordinates(place: Place) -> bool:
    """Whether the place has its own position, both halves of it (the Map's pins and its
    «N places have no coordinates» use the same rule)."""

    return place.latitude is not None and place.longitude is not None


async def list_places(
    *,
    q: str | None,
    type: PlaceType | None,
    sort: PlaceSort,
    limit: int,
    cursor: str | None,
    workspace: OperationContext,
    db: AsyncSession,
    coordinates: PlaceCoordinates | None = None,
    rank: Callable[[str, Sequence[str]], float] | None = None,
) -> PlacePageOut:
    """Search over every name a place ever had, in any script; pages in
    Python like the sources list (a cursor holds the last row's sort key).

    ``rank`` (the global search) scores each selected row by its title and other
    names; higher scores come first, ties in the list's own order, before the
    page is cut, so no match is lost past the first page. No cursor then."""

    workspace_id = workspace.workspace_id
    codec = PLACE_CURSORS[sort]
    query = {
        "q": q,
        "type": type.value if type else None,
        "coordinates": coordinates.value if coordinates else None,
    }
    after = codec.decode(cursor, query=query) if cursor else None
    index = await load_places(db, workspace_id, clock.today())
    usage = await load_usage(db, workspace_id)
    graph = (await store.load_graph(db, workspace_id)).graph
    words = [name_rules.search_forms(word) for word in (q or "").split()]
    words = [forms for forms in words if forms]
    selected = []
    for place_id, place in index.rows.items():
        if type is not None and place.type != type.value:
            continue
        if coordinates is not None and has_coordinates(place) != (
            coordinates is PlaceCoordinates.WITH
        ):
            continue
        if words:
            key = name_rules.search_key(name.name for name in index.name_rows.get(place_id, []))
            if not all(any(form in key for form in forms) for forms in words):
                continue
        item = summary(index, place_id, usage, graph)
        selected.append((_comparable(_sort_key(sort, item)), item))
    selected.sort(key=lambda entry: entry[0])
    total = len(selected)
    if rank is not None:
        selected.sort(key=lambda entry: -rank(entry[1]["name"], entry[1]["other_names"]))
    if after is not None:
        mark = _comparable(tuple(after))
        selected = [entry for entry in selected if entry[0] > mark]
    page = selected[:limit]
    has_more = len(selected) > limit
    next_cursor = (
        codec.encode(*_sort_key(sort, page[-1][1]), query=query)
        if has_more and page and rank is None
        else None
    )
    return PlacePageOut.model_validate(
        {
            "items": [item for _key, item in page],
            "next_cursor": next_cursor,
            "has_more": has_more,
            "total": total,
        }
    )


def _once(
    here: list[store.Participation],
) -> list[tuple[store.Participation, list[store.Participation]]]:
    """Each event once, in the order given, with every participation it has here."""

    found: dict[UUID, tuple[store.Participation, list[store.Participation]]] = {}
    for item in here:
        found.setdefault(item.event.id, (item, []))[1].append(item)
    return list(found.values())


def _dated_order(row) -> tuple:
    return (row.date_earliest is not None, row.date_earliest or date.min, row.position)


async def place_page(db: AsyncSession, workspace_id: UUID, place_id: UUID) -> dict:
    place = await writes.get_place(db, workspace_id, place_id)
    today = clock.today()
    index = await load_places(db, workspace_id, today)
    node = index.places.nodes[place_id]
    current_name = place_rules.name_on(node.names, today)
    current_link = place_rules.valid_on(node.parents, today)
    rows = await store.load_graph(db, workspace_id)
    usage = await load_usage(db, workspace_id)
    within = index.within(place_id)
    here = sorted(
        (item for pid in within for item in usage.events.get(pid, [])), key=store.event_order
    )
    view = await views.load_view(db, workspace_id, participations=here, rows=rows)
    snap = view.snap
    by_person: dict[UUID, list[dict]] = defaultdict(list)
    born: set[UUID] = set()
    married: set[UUID] = set()
    died: set[UUID] = set()
    for item in here:
        for person_id in usage.people(item, rows.graph):
            events = by_person[person_id]
            if all(event["id"] != item.event.id for event in events):
                events.append({**view.event(item.event.id), "role": item.participant.role})
            if item.event.type in _BIRTH:
                born.add(person_id)
            elif item.event.type in _MARRIAGE:
                married.add(person_id)
            elif item.event.type in _DEATH:
                died.add(person_id)

    def by_name(person_id: UUID) -> tuple:
        person = snap.summary(person_id)
        return (
            name_rules.sort_key(person["surname"]) or "￿",
            name_rules.sort_key(person["given"]),
            str(person_id),
        )

    sources = (
        await db.execute(
            select(Source, Repository)
            .outerjoin(
                Repository,
                (Repository.id == Source.repository_id)
                & (Repository.workspace_id == Source.workspace_id),
            )
            .where(Source.workspace_id == workspace_id, Source.place_id.in_(within))
            .order_by(Source.number)
        )
    ).all()
    links = sorted(index.link_rows.get(place_id, []), key=_dated_order)
    children = sorted(
        index.places.children(place_id),
        key=lambda pair: (name_rules.sort_key(index.name(pair[0])), str(pair[0])),
    )
    return {
        **summary(index, place_id, usage, rows.graph),
        "latitude": place.latitude,
        "longitude": place.longitude,
        "note": place.note,
        "names": [
            {
                "name": row.name,
                "lang": row.lang,
                "position": row.position,
                "valid": date_out(store.event_date(row)),  # type: ignore[arg-type]
                "current": current_name is not None and current_name.id == row.id,
            }
            for row in sorted(index.name_rows.get(place_id, []), key=_dated_order)
        ],
        "parents": [
            {
                "parent": index.ref(row.parent_id),
                "position": row.position,
                "valid": date_out(store.event_date(row)),  # type: ignore[arg-type]
                "current": current_link is not None and current_link.id == row.id,
                "name_then": index.full_name(row.parent_id, row.date_earliest or row.date_latest),
            }
            for row in links
            if row.parent_id in index
        ],
        "child_places": [
            {
                "place": index.ref(child_id),
                "valid": date_out(
                    store.event_date(
                        next(r for r in index.link_rows[child_id] if r.id == link.id)  # type: ignore[arg-type]
                    )
                ),
                "current": link.holds(today),
            }
            for child_id, link in children
        ],
        "events_here": [
            {
                **view.event(item.event.id),
                "people": [
                    {"id": pid, "display_name": snap.display_name(pid)}
                    for pid in dict.fromkeys(
                        pid for part in parts for pid in usage.people(part, rows.graph)
                    )
                ],
            }
            for item, parts in _once(here)
        ],
        "people_here": [
            {"person": snap.summary(person_id), "events": events}
            for person_id, events in sorted(by_person.items(), key=lambda pair: by_name(pair[0]))
        ],
        "born_here": [snap.summary(pid) for pid in sorted(born, key=by_name)],
        "married_here": [snap.summary(pid) for pid in sorted(married, key=by_name)],
        "died_here": [snap.summary(pid) for pid in sorted(died, key=by_name)],
        "sources": [source_ref(source, repository) for source, repository in sources],
        "created_at": place.created_at,
        "updated_at": place.updated_at,
    }


async def get_place(place_id: UUID, workspace: OperationContext, db: AsyncSession) -> PlaceOut:
    """A merged place's id answers with the one that stays (its own ``id``)."""

    workspace_id = workspace.workspace_id
    place_id = await store.read_as(db, workspace_id, "place", place_id)
    return PlaceOut.model_validate(await place_page(db, workspace_id, place_id))
