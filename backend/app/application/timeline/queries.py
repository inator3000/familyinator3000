"""The family timeline: events of the people in scope by date, and their
lifespans grouped by generation from the focus person."""

from __future__ import annotations

from collections import deque
from datetime import date
from uuid import UUID

from inator_backend_kit.context import OperationContext
from inator_backend_kit.pagination import CursorCodec
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import clock, errors
from app.application.archive import store, views
from app.application.archive.places import load_places
from app.application.archive.summaries import snapshot
from app.application.tree.queries import default_focus
from app.contracts.events import EventType
from app.contracts.timeline import (
    TimelineOrder,
    TimelinePageOut,
    TimelinePeopleOut,
    TimelineScope,
)
from app.domain import dates
from app.domain import event_order as event_rules
from app.domain import names as name_rules
from app.domain.graph import FamilyGraph
from db.models import Person

# Version 2: the order of ``event_order.chronological`` (exact days ahead of
# approximate ones within a year); a version-1 cursor is refused. Each direction
# has its own sort, so a cursor of one is refused by the other.
TIMELINE_CURSORS = {
    order: CursorCodec(
        namespace="familyinator.timeline",
        sort=sort,
        version=2,
        key_types=(int, int, int, int, int, int, str, UUID),
    )
    for order, sort in ((TimelineOrder.OLDEST, "date"), (TimelineOrder.NEWEST, "date-desc"))
}


def generations(graph: FamilyGraph, focus: UUID, allowed: set[UUID] | None) -> dict[UUID, int]:
    """Steps from the focus: +1 per parent, -1 per child, 0 per partner;
    the nearest path wins. ``allowed`` limits the walk to those people."""

    found = {focus: 0}
    queue = deque([focus])
    while queue:
        person_id = queue.popleft()
        level = found[person_id]
        steps = [
            *((pid, level + 1) for pid in sorted(graph.parent_ids(person_id), key=str)),
            *((pid, level - 1) for pid in graph.children_ids(person_id)),
            *((pid, level) for pid in graph.partner_ids(person_id)),
        ]
        for pid, next_level in steps:
            if pid in found or (allowed is not None and pid not in allowed):
                continue
            found[pid] = next_level
            queue.append(pid)
    return found


async def _focus(
    db: AsyncSession, workspace: OperationContext, person_id: UUID | None
) -> UUID | None:
    if person_id is not None:
        await store.get_person(db, workspace.workspace_id, person_id)
        return person_id
    return await default_focus(db, workspace)


def in_scope(graph: FamilyGraph, focus: UUID | None, scope: TimelineScope) -> set[UUID] | None:
    """The people of the scope; None: everyone."""

    if scope is TimelineScope.EVERYONE:
        return None
    if focus is None:
        return set()
    if scope is TimelineScope.ANCESTORS:
        return {focus, *graph.ancestors(focus)}
    if scope is TimelineScope.DESCENDANTS:
        return {focus, *graph.descendants(focus)}
    return {focus}


def _key(event, order: TimelineOrder) -> tuple:
    undated, year, precision, day, rank = event_rules.chronological(
        store.event_date(event), event.type, event.custom_type
    )
    stored = event.date_sort_key or 0
    if order is TimelineOrder.NEWEST:
        # Latest year, day and place in a life first; within a year exact days still
        # come before approximate dates, and undated events stay last.
        year, day, rank, stored = -year, -day, -rank, -stored
    return (
        undated,
        year,
        precision,
        day,
        rank,
        stored,
        event.created_at.isoformat(),
        event.id,
    )


def _list_year(event) -> int | None:
    value = store.event_date(event)
    place = dates.chronology(value) if value is not None else None
    return place[0] if place is not None else None


def _comparable(key: tuple) -> tuple:
    return tuple(str(part) if isinstance(part, UUID) else part for part in key)


async def timeline(
    *,
    person_id: UUID | None,
    scope: TimelineScope,
    types: list[EventType],
    place_id: UUID | None,
    from_year: int | None,
    to_year: int | None,
    order: TimelineOrder,
    limit: int,
    cursor: str | None,
    workspace: OperationContext,
    db: AsyncSession,
) -> TimelinePageOut:
    workspace_id = workspace.workspace_id
    focus = await _focus(db, workspace, person_id)
    query = {
        "person_id": str(focus) if focus else None,
        "scope": scope.value,
        "types": ",".join(sorted(t.value for t in types)) or None,
        "place_id": str(place_id) if place_id else None,
        "from_year": str(from_year) if from_year is not None else None,
        "to_year": str(to_year) if to_year is not None else None,
    }
    codec = TIMELINE_CURSORS[order]
    after = codec.decode(cursor, query=query) if cursor else None
    rows = await store.load_graph(db, workspace_id)
    graph = rows.graph
    people = in_scope(graph, focus, scope)
    places = None
    if place_id is not None:
        index = await load_places(db, workspace_id, clock.today())
        if place_id not in index:
            raise errors.place_not_found("place_id")
        places = index.within(place_id)
    wanted_types = {t.value for t in types}
    low = date(from_year, 1, 1) if from_year is not None else None
    high = date(to_year, 12, 31) if to_year is not None else None
    chosen: dict[UUID, store.Participation] = {}
    for item in await store.load_participations(db, workspace_id, principal_only=True):
        event = item.event
        if event.id in chosen:
            continue
        if wanted_types and event.type not in wanted_types:
            continue
        if places is not None and event.place_id not in places:
            continue
        if low is not None or high is not None:
            if event.date_sort_key is None:
                continue
            if low is not None and event.date_latest is not None and event.date_latest < low:
                continue
            if high is not None and event.date_earliest is not None and event.date_earliest > high:
                continue
        if people is not None:
            participant = item.participant
            if participant.person_id is not None:
                principals = {participant.person_id}
            else:
                family = graph.families.get(participant.family_id)  # type: ignore[arg-type]
                principals = set(family.partners) if family else set()
            if not principals & people:
                continue
        chosen[event.id] = item
    ordered = sorted(chosen.values(), key=lambda item: _comparable(_key(item.event, order)))
    total = len(ordered)
    if after is not None:
        mark = _comparable(tuple(after))
        ordered = [item for item in ordered if _comparable(_key(item.event, order)) > mark]
    page = ordered[:limit]
    has_more = len(ordered) > limit
    next_cursor = (
        codec.encode(*_key(page[-1].event, order), query=query) if has_more and page else None
    )
    view = await views.load_view(db, workspace_id, participations=page, rows=rows)
    return TimelinePageOut.model_validate(
        {
            "focus_id": focus,
            "items": [
                {**view.event(item.event.id), "list_year": _list_year(item.event)} for item in page
            ],
            "next_cursor": next_cursor,
            "has_more": has_more,
            "total": total,
        }
    )


def _life_end(vital: dict | None, conflict: bool) -> dict | None:
    if vital is None or vital["date"] is None or vital["date"]["start"] is None:
        return None
    value = vital["date"]
    return {
        "year": value["start"]["year"],
        "approx": value["qualifier"] != "exact",
        "conflict": conflict,
    }


async def lifespans(
    *,
    person_id: UUID | None,
    scope: TimelineScope,
    workspace: OperationContext,
    db: AsyncSession,
) -> TimelinePeopleOut:
    workspace_id = workspace.workspace_id
    focus = await _focus(db, workspace, person_id)
    rows = await store.load_graph(db, workspace_id)
    people = in_scope(rows.graph, focus, scope)
    if people is None:
        people = set(
            (
                await db.execute(select(Person.id).where(Person.workspace_id == workspace_id))
            ).scalars()
        )
    allowed = None if scope is TimelineScope.EVERYONE else people
    levels = generations(rows.graph, focus, allowed) if focus else {}
    snap = await snapshot(db, workspace_id, people, rows=rows)
    items = []
    for pid in people:
        summary = snap.summary(pid)
        items.append(
            {
                "person": summary,
                "generation": levels.get(pid),
                "start": _life_end(summary["birth"], "birth" in summary["conflicts"]),
                "end": None
                if summary["living"]
                else _life_end(summary["death"], "death" in summary["conflicts"]),
            }
        )

    def order(item: dict) -> tuple:
        level = item["generation"]
        start = item["start"]
        return (
            level is None,
            -(level or 0),
            start is None,
            start["year"] if start else 0,
            name_rules.sort_key(item["person"]["display_name"]),
            str(item["person"]["id"]),
        )

    items.sort(key=order)
    return TimelinePeopleOut.model_validate(
        {"focus": snap.summary(focus) if focus else None, "people": items}
    )
