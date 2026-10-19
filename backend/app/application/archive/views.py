"""Whole responses: a person's page, a family, an event. Each loads what it
shows once and presents people through the one summary presenter."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store
from app.application.archive.presenters import date_out, event_out
from app.application.archive.summaries import (
    Snapshot,
    name_display,
    name_script,
    snapshot,
)
from app.domain.people import ENDING_TYPES
from db.models import Event, EventParticipant, Family


class FamilyDates:
    """A family's preferred marriage and divorce, and whether it ended."""

    def __init__(self, items: Iterable[store.Participation]) -> None:
        self.by_family: dict[UUID, list[store.Participation]] = defaultdict(list)
        for item in items:
            if item.participant.family_id is not None and item.participant.role == "principal":
                self.by_family[item.participant.family_id].append(item)

    def _preferred(self, family_id: UUID, event_type: str) -> store.Participation | None:
        candidates = [
            item for item in self.by_family.get(family_id, []) if item.event.type == event_type
        ]
        return next((item for item in candidates if item.participant.preferred), None) or (
            candidates[0] if candidates else None
        )

    def date(self, family_id: UUID, event_type: str) -> dict | None:
        item = self._preferred(family_id, event_type)
        if item is None:
            return None
        return {
            "event_id": item.event.id,
            "date": date_out(store.event_date(item.event)),
            "place_text": item.event.place_text,
        }

    def display(self, family_id: UUID, event_type: str) -> str | None:
        item = self._preferred(family_id, event_type)
        value = store.event_date(item.event) if item else None
        return value.display if value else None

    def ended(self, family_id: UUID) -> bool:
        return any(item.event.type in ENDING_TYPES for item in self.by_family.get(family_id, []))


class View:
    def __init__(
        self,
        snap: Snapshot,
        events: dict[UUID, Event],
        participants: dict[UUID, list[EventParticipant]],
        family_dates: FamilyDates,
    ) -> None:
        self.snap = snap
        self.events = events
        self.participants = participants
        self.family_dates = family_dates

    @property
    def graph(self):
        return self.snap.graph

    def summary(self, person_id: UUID | None) -> dict | None:
        return self.snap.summary(person_id) if person_id is not None else None

    def family_name(self, family_id: UUID) -> str:
        family = self.graph.families.get(family_id)
        partners = [self.snap.display_name(pid) for pid in family.partners] if family else []
        return " & ".join(partners) if partners else "Unknown parents"

    def event(self, event_id: UUID) -> dict:
        return event_out(
            self.events[event_id],
            self.participants.get(event_id, []),
            person_name=self.snap.display_name,
            family_name=self.family_name,
            event_date=store.event_date,
        )

    def family(self, family_id: UUID) -> dict:
        row: Family = self.snap.rows.families[family_id]
        node = self.graph.families[family_id]
        family_events = sorted(
            {
                item.event.id: item.event for item in self.family_dates.by_family.get(family_id, [])
            }.values(),
            key=store.event_order,
        )
        return {
            "id": row.id,
            "partner1": self.summary(row.partner1_id),
            "partner2": self.summary(row.partner2_id),
            "kind": row.kind,
            "note": row.note,
            "children": [
                {
                    "person": self.snap.summary(link.child_id),
                    "relation1": link.relation1,
                    "relation2": link.relation2,
                    "position": link.position,
                }
                for link in node.children
            ],
            "marriage": self.family_dates.date(family_id, "marriage"),
            "divorce": self.family_dates.date(family_id, "divorce"),
            "ended": self.family_dates.ended(family_id),
            "events": [self.event(event.id) for event in family_events],
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }


async def load_view(
    db: AsyncSession,
    workspace_id: UUID,
    *,
    person_ids: Iterable[UUID] = (),
    family_ids: Iterable[UUID] = (),
    event_ids: Iterable[UUID] = (),
    participations: Iterable[store.Participation] = (),
    rows: store.GraphRows | None = None,
) -> View:
    """Everything shown about these people, families (with their partners,
    children and events) and events (with their participants)."""

    rows = rows or await store.load_graph(db, workspace_id)
    families = set(family_ids)
    people = set(person_ids)
    for family_id in families:
        node = rows.graph.families[family_id]
        people.update(node.partners)
        people.update(link.child_id for link in node.children)
    family_items = await store.load_participations(
        db, workspace_id, person_ids=(), family_ids=families, principal_only=True
    )
    events = {item.event.id: item.event for item in (*participations, *family_items)}
    wanted = set(event_ids) - set(events)
    for event_id in wanted:
        events[event_id] = await store.get_event(db, workspace_id, event_id)
    participants = await store.event_participants(db, workspace_id, events)
    for members in participants.values():
        for participant in members:
            if participant.person_id is not None:
                people.add(participant.person_id)
            elif participant.family_id in rows.graph.families:
                people.update(rows.graph.families[participant.family_id].partners)
    snap = await snapshot(db, workspace_id, people, rows=rows)
    return View(snap, events, participants, FamilyDates(family_items))


async def summaries(
    db: AsyncSession, workspace_id: UUID, person_ids: Iterable[UUID]
) -> dict[UUID, dict]:
    snap = await snapshot(db, workspace_id, set(person_ids))
    return {pid: snap.summary(pid) for pid in person_ids}


async def person_page(db: AsyncSession, workspace_id: UUID, person_id: UUID) -> dict:
    person = await store.get_person(db, workspace_id, person_id)
    rows = await store.load_graph(db, workspace_id)
    graph = rows.graph
    partner_families = graph.partner_families(person_id)
    own = await store.load_participations(db, workspace_id, person_ids={person_id}, family_ids=())
    siblings = graph.siblings(person_id)
    shown = {
        person_id,
        *(parent.person_id for parent in graph.parents(person_id)),
        *(sibling.person_id for sibling in siblings),
        *(pid for sibling in siblings for pid in sibling.through),
    }
    view = await load_view(
        db,
        workspace_id,
        person_ids=shown,
        family_ids={family.id for family in partner_families}
        | {family.id for family in graph.child_families(person_id)},
        participations=own,
        rows=rows,
    )
    snap = view.snap
    summary = snap.summary(person_id)

    events = []
    for item in own:
        events.append(
            {
                **view.event(item.event.id),
                "role": item.participant.role,
                "preferred": item.participant.preferred,
                "family": None,
            }
        )
    for family in partner_families:
        other = family.other_partner(person_id)
        for item in view.family_dates.by_family.get(family.id, []):
            if item.event.id in {event["id"] for event in events}:
                continue  # also on the page as the person's own part in it
            events.append(
                {
                    **view.event(item.event.id),
                    "role": "principal",
                    "preferred": item.participant.preferred,
                    "family": {
                        "id": family.id,
                        "partner_id": other,
                        "partner_name": snap.display_name(other) if other else None,
                    },
                }
            )
    by_id = {event.id: event for event in view.events.values()}
    events.sort(key=lambda item: store.event_order(by_id[item["id"]]))

    names = snap.names.get(person_id, [])
    relatives = {
        "parents": [
            {
                "family_id": family.id,
                "kind": rows.families[family.id].kind,
                "parents": [
                    {
                        "person": snap.summary(partner_id),
                        "relation": family.link(person_id).relation_to(slot),  # type: ignore[union-attr]
                    }
                    for slot, partner_id in ((1, family.partner1_id), (2, family.partner2_id))
                    if partner_id is not None
                ],
            }
            for family in graph.child_families(person_id)
        ],
        "families": [
            {
                "family_id": family.id,
                "kind": rows.families[family.id].kind,
                "partner": view.summary(family.other_partner(person_id)),
                "marriage": view.family_dates.date(family.id, "marriage"),
                "divorce": view.family_dates.date(family.id, "divorce"),
                "ended": view.family_dates.ended(family.id),
                "children": [
                    {
                        "person": snap.summary(link.child_id),
                        "relation": link.relation_to(family.slot_of(person_id) or 1),
                        "other_relation": link.relation_to(3 - (family.slot_of(person_id) or 1))
                        if family.other_partner(person_id) is not None
                        else None,
                        "position": link.position,
                    }
                    for link in family.children
                ],
            }
            for family in partner_families
        ],
        "siblings": [
            {
                "person": snap.summary(sibling.person_id),
                "kind": sibling.kind,
                "family_id": sibling.family_id,
                "through": [snap.summary(pid) for pid in sibling.through],
            }
            for sibling in siblings
        ],
    }
    return {
        **summary,
        "names": [
            {
                "id": name.id,
                "position": name.position,
                "type": name.type,
                "given": name.given,
                "patronymic": name.patronymic,
                "surname": name.surname,
                "prefix": name.prefix,
                "suffix": name.suffix,
                "nickname": name.nickname,
                "note": name.note,
                "script": name_script(name),
                "display": name_display(name),
            }
            for name in names
        ],
        "living_override": person.living_override,
        "living_derived": snap.living_derived(person_id),
        "oldest_line": snap.oldest_line(person_id),
        "biography": person.biography,
        "events": events,
        "relatives": relatives,
        "created_at": person.created_at,
    }


async def family_page(db: AsyncSession, workspace_id: UUID, family_id: UUID) -> dict:
    await store.get_family(db, workspace_id, family_id)
    view = await load_view(db, workspace_id, family_ids={family_id})
    return view.family(family_id)


async def event_page(db: AsyncSession, workspace_id: UUID, event_id: UUID) -> dict:
    view = await load_view(db, workspace_id, event_ids={event_id})
    return view.event(event_id)
