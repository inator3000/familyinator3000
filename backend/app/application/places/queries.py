"""The places list and a place's page."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from inator_backend_kit.context import OperationContext
from inator_backend_kit.pagination import CursorCodec, CursorQueryMismatch
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import clock
from app.application.archive import store, views
from app.application.archive.citations import source_ref
from app.application.archive.places import PlaceIndex, load_places
from app.application.archive.presenters import date_out
from app.application.archive.summaries import Snapshot, snapshot
from app.application.places import writes
from app.contracts.place_refs import PlaceType
from app.contracts.places import (
    PlaceCoordinates,
    PlaceEventPageOut,
    PlaceOut,
    PlacePageOut,
    PlacePeoplePageOut,
    PlacePeoplePart,
    PlaceSort,
)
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
# A place page's lists: this many rows with the page, the rest a page at a time (a
# region's page once held every event inside it, megabytes of them). A cursor holds the
# last row's id.
PAGE_ROWS = 50
_EVENT_ROWS = CursorCodec(namespace="familyinator.place", sort="events", key_types=(UUID,))
_PEOPLE_ROWS = CursorCodec(namespace="familyinator.place", sort="people", key_types=(UUID,))
_FACTS = {
    PlacePeoplePart.BORN: "birth",
    PlacePeoplePart.MARRIED: "marriage",
    PlacePeoplePart.DIED: "death",
}


@dataclass
class Usage:
    """The workspace's principal parts in events, by the event's place."""

    events: dict[UUID, list[store.Participation]] = field(default_factory=lambda: defaultdict(list))

    @classmethod
    def of(cls, principals: Iterable[store.Participation]) -> Usage:
        usage = cls()
        for item in principals:
            if item.event.place_id is not None:
                usage.events[item.event.place_id].append(item)
        return usage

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


@dataclass
class Here:
    """What happened at a place and inside it, and to whom."""

    place_id: UUID
    index: PlaceIndex
    usage: Usage
    rows: store.GraphRows
    snap: Snapshot
    # By date, an event's principals in their recorded order.
    items: list[store.Participation]
    # Each person's events here with their part in each, in the same order.
    by_person: dict[UUID, dict[UUID, str]]
    # Everyone of ``by_person``, by name.
    named: list[UUID]
    # Whether ``snap`` holds the whole archive.
    whole: bool

    def people(self, part: PlacePeoplePart = PlacePeoplePart.ALL) -> list[UUID]:
        """Everyone with an event here, or with their birth, marriage or death, by name."""

        if part is PlacePeoplePart.ALL:
            return self.named
        found = {
            person_id
            for item in self.items
            if item.event.type == _FACTS[part]
            for person_id in self.usage.people(item, self.rows.graph)
        }
        return [person_id for person_id in self.named if person_id in found]

    async def view(self, db: AsyncSession, workspace_id: UUID, events: set[UUID]) -> views.View:
        shown = [item for item in self.items if item.event.id in events]
        return await views.load_view(
            db,
            workspace_id,
            participations=shown,
            rows=self.rows,
            snap=self.snap if self.whole else None,
        )

    def event_rows(self, view: views.View, shown: list[tuple]) -> list[dict]:
        return [
            {
                **view.event(item.event.id),
                "people": [
                    {"id": pid, "display_name": self.snap.display_name(pid)}
                    for pid in dict.fromkeys(
                        pid for part in parts for pid in self.usage.people(part, self.rows.graph)
                    )
                ],
            }
            for item, parts in shown
        ]

    def person_rows(self, view: views.View, shown: list[UUID]) -> list[dict]:
        return [
            {
                "person": self.snap.summary(person_id),
                "events": [
                    {**view.event(event_id), "role": role}
                    for event_id, role in self.by_person[person_id].items()
                ],
            }
            for person_id in shown
        ]


async def _here(
    db: AsyncSession, workspace_id: UUID, place_id: UUID, *, written: bool = False
) -> Here:
    """``written``: inside the transaction that changed the archive, whose kept snapshot is
    the one from before; everything is read again."""

    if written:
        index = await load_places(db, workspace_id, clock.today())
        rows = await store.load_graph(db, workspace_id)
        usage = await load_usage(db, workspace_id)
    else:
        snap = await snapshot(db, workspace_id)
        index, rows, usage = snap.places, snap.rows, Usage.of(snap.principals)
    items = [item for pid in index.within(place_id) for item in usage.events.get(pid, [])]
    items.sort(key=lambda item: (store.event_order(item), item.participant.position))
    by_person: dict[UUID, dict[UUID, str]] = defaultdict(dict)
    for item in items:
        for person_id in usage.people(item, rows.graph):
            by_person[person_id].setdefault(item.event.id, item.participant.role)
    if written:
        snap = await snapshot(db, workspace_id, by_person, rows=rows)

    def by_name(person_id: UUID) -> tuple:
        person = snap.summary(person_id)
        return (
            name_rules.sort_key(person["surname"]) or "\uffff",
            name_rules.sort_key(person["given"]),
            str(person_id),
        )

    named = sorted(by_person, key=by_name)
    return Here(place_id, index, usage, rows, snap, items, by_person, named, not written)


def _page[Row](
    rows: list[Row],
    row_id: Callable[[Row], Hashable],
    codec: CursorCodec,
    query: dict,
    cursor: str | None = None,
    limit: int = PAGE_ROWS,
) -> tuple[list[Row], str | None]:
    """The rows after ``cursor`` and the next cursor. A cursor whose row is gone is of
    another list: the client starts over."""

    start = 0
    if cursor is not None:
        (last,) = codec.decode(cursor, query=query)
        start = next((n for n, row in enumerate(rows, 1) if row_id(row) == last), -1)
        if start < 0:
            raise CursorQueryMismatch("The list has changed since this page was read")
    shown = rows[start : start + limit]
    more = start + limit < len(rows)
    return shown, codec.encode(row_id(shown[-1]), query=query) if more else None  # type: ignore[arg-type]


def _event_page(here: Here, cursor: str | None = None, limit: int = PAGE_ROWS):
    return _page(
        _once(here.items),
        lambda row: row[0].event.id,
        _EVENT_ROWS,
        {"place": str(here.place_id)},
        cursor,
        limit,
    )


def _people_page(
    here: Here, part: PlacePeoplePart, cursor: str | None = None, limit: int = PAGE_ROWS
):
    query = {"place": str(here.place_id), "part": part.value}
    return _page(here.people(part), lambda row: row, _PEOPLE_ROWS, query, cursor, limit)


async def place_events(
    place_id: UUID,
    cursor: str | None,
    limit: int,
    workspace: OperationContext,
    db: AsyncSession,
) -> PlaceEventPageOut:
    """A place's events by date, a page at a time."""

    workspace_id = workspace.workspace_id
    place_id = await store.read_as(db, workspace_id, "place", place_id)
    await writes.get_place(db, workspace_id, place_id)
    here = await _here(db, workspace_id, place_id)
    shown, following = _event_page(here, cursor, limit)
    view = await here.view(db, workspace_id, {item.event.id for item, _parts in shown})
    return PlaceEventPageOut.model_validate(
        {
            "items": here.event_rows(view, shown),
            "next_cursor": following,
            "has_more": following is not None,
        }
    )


async def place_people(
    place_id: UUID,
    part: PlacePeoplePart,
    cursor: str | None,
    limit: int,
    workspace: OperationContext,
    db: AsyncSession,
) -> PlacePeoplePageOut:
    """The people with an event at a place, by name, a page at a time."""

    workspace_id = workspace.workspace_id
    place_id = await store.read_as(db, workspace_id, "place", place_id)
    await writes.get_place(db, workspace_id, place_id)
    here = await _here(db, workspace_id, place_id)
    shown, following = _people_page(here, part, cursor, limit)
    events = {event_id for person_id in shown for event_id in here.by_person[person_id]}
    view = await here.view(db, workspace_id, events)
    return PlacePeoplePageOut.model_validate(
        {
            "items": here.person_rows(view, shown),
            "next_cursor": following,
            "has_more": following is not None,
        }
    )


async def place_page(
    db: AsyncSession, workspace_id: UUID, place_id: UUID, *, written: bool = True
) -> dict:
    place = await writes.get_place(db, workspace_id, place_id)
    today = clock.today()
    here = await _here(db, workspace_id, place_id, written=written)
    index, usage, rows, snap = here.index, here.usage, here.rows, here.snap
    within = index.within(place_id)
    node = index.places.nodes[place_id]
    current_name = place_rules.name_on(node.names, today)
    current_link = place_rules.valid_on(node.parents, today)
    events, events_cursor = _event_page(here)
    people, people_cursor = _people_page(here, PlacePeoplePart.ALL)
    lived = {part: _people_page(here, part) for part in _FACTS}
    view = await here.view(
        db,
        workspace_id,
        {item.event.id for item, _parts in events}
        | {event_id for person_id in people for event_id in here.by_person[person_id]},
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
        "events_here": here.event_rows(view, events),
        "events_cursor": events_cursor,
        "people_here": here.person_rows(view, people),
        "people_cursor": people_cursor,
        **{
            f"{part.value}_here": [snap.summary(person_id) for person_id in shown]
            for part, (shown, _following) in lived.items()
        },
        **{f"{part.value}_cursor": following for part, (_shown, following) in lived.items()},
        "sources": [source_ref(source, repository) for source, repository in sources],
        "created_at": place.created_at,
        "updated_at": place.updated_at,
        "version": place.version,
    }


async def get_place(place_id: UUID, workspace: OperationContext, db: AsyncSession) -> PlaceOut:
    """A merged place's id answers with the one that stays (its own ``id``)."""

    workspace_id = workspace.workspace_id
    place_id = await store.read_as(db, workspace_id, "place", place_id)
    return PlaceOut.model_validate(await place_page(db, workspace_id, place_id, written=False))
