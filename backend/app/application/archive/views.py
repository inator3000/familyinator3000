"""Whole responses: a person's page, a family, an event. Each loads what it
shows once and presents people through the one summary presenter."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store
from app.application.archive.citations import (
    CitationRows,
    load_citations,
    proof_state,
    source_ref,
)
from app.application.archive.places import PlaceIndex
from app.application.archive.presenters import date_out, event_label, event_out
from app.application.archive.suggestions import (
    name_hints,
    photo_gap,
    research_data,
    sex_hint,
    suggestions,
)
from app.application.archive.summaries import (
    Snapshot,
    name_display,
    name_script,
    snapshot,
)
from app.application.media import reads as media_reads
from app.application.media.presenters import portrait_out
from app.application.media.reads import MediaRefs
from app.domain import relatives_uk
from app.domain.graph import FamilyNode, Sibling, shown_kind
from app.domain.people import ENDING_TYPES
from db.models import Event, EventParticipant, Family, PersonName


class FamilyDates:
    """A family's preferred marriage and divorce, and whether it ended."""

    def __init__(self, items: Iterable[store.Participation], places: PlaceIndex) -> None:
        self.places = places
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
            "place": self.places.of(item.event),
            "place_text": item.event.place_text,
        }

    def display(self, family_id: UUID, event_type: str) -> str | None:
        item = self._preferred(family_id, event_type)
        value = store.event_date(item.event) if item else None
        return value.display if value else None

    def ended(self, family_id: UUID) -> bool:
        return any(item.event.type in ENDING_TYPES for item in self.by_family.get(family_id, []))

    def kind(self, family_id: UUID, stored: str) -> str:
        """The kind the family is shown as (``graph.shown_kind``)."""

        return shown_kind(
            stored,
            any(item.event.type == "marriage" for item in self.by_family.get(family_id, [])),
        )


class View:
    def __init__(
        self,
        snap: Snapshot,
        events: dict[UUID, Event],
        participants: dict[UUID, list[EventParticipant]],
        family_dates: FamilyDates,
        citations: CitationRows,
        media: MediaRefs,
    ) -> None:
        self.snap = snap
        self.events = events
        self.participants = participants
        self.family_dates = family_dates
        self.citations = citations
        self.media = media

    @property
    def graph(self):
        return self.snap.graph

    def summary(self, person_id: UUID | None) -> dict | None:
        return self.snap.summary(person_id) if person_id is not None else None

    def family_name(self, family_id: UUID) -> str:
        family = self.graph.families.get(family_id)
        partners = [self.snap.display_name(pid) for pid in family.partners] if family else []
        return " & ".join(partners) if partners else "Unknown parents"

    def event_proof(self, event_id: UUID) -> str:
        conflicting = any(
            participant.role == "principal"
            and participant.person_id is not None
            and event_id in self.snap.conflicting_event_ids(participant.person_id)
            for participant in self.participants.get(event_id, [])
        )
        return proof_state(
            conflicting=conflicting, cited=bool(self.citations.rows_for("event", event_id))
        )

    def event(self, event_id: UUID) -> dict:
        return {
            **event_out(
                self.events[event_id],
                self.participants.get(event_id, []),
                person_name=self.snap.display_name,
                family_name=self.family_name,
                portrait=self.snap.portrait,
                event_date=store.event_date,
            ),
            "place": self.snap.places.of(self.events[event_id]),
            "citations": self.citations.event(event_id),
            "proof": self.event_proof(event_id),
            "media": self.media.of("event", event_id),
        }

    def event_fact_label(self, event_id: UUID) -> str:
        return fact_label_for_event(self.events[event_id])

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
                    "citations": self.citations.link(family_id, link.child_id),
                }
                for link in node.children
            ],
            "marriage": self.family_dates.date(family_id, "marriage"),
            "divorce": self.family_dates.date(family_id, "divorce"),
            "ended": self.family_dates.ended(family_id),
            "events": [self.event(event.id) for event in family_events],
            "citations": self.citations.family(family_id),
            "media": self.media.of("family", family_id),
            "created_at": row.created_at,
            "updated_at": row.updated_at,
            "version": row.version,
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
    name_ids: Iterable[UUID] = (),
    cited_people: Iterable[UUID] = (),
    media_people: Iterable[UUID] = (),
    snap: Snapshot | None = None,
) -> View:
    """Everything shown about these people, families (with their partners,
    children and events) and events (with their participants). ``snap``: the whole
    archive's snapshot, where the caller has it."""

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
    if snap is None:
        snap = await snapshot(db, workspace_id, people, rows=rows)
    citations = await load_citations(
        db,
        workspace_id,
        event_ids=events,
        name_ids=name_ids,
        family_ids=families,
        person_ids=cited_people,
    )
    media = await media_reads.load_refs(
        db,
        workspace_id,
        snap.places,
        person_ids=media_people,
        event_ids=events,
        family_ids=families,
    )
    return View(
        snap, events, participants, FamilyDates(family_items, snap.places), citations, media
    )


def fact_label_for_event(event: Event) -> str:
    value = store.event_date(event)
    label = event_label(event)
    return f"{label} · {value.display}" if value is not None else label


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
    step_parents = graph.step_parents(person_id)
    stepchildren = {
        family.id: graph.stepchildren(person_id, family.id) for family in partner_families
    }
    view = await _page_view(
        db,
        workspace_id,
        person_id,
        rows,
        own,
        partner_families,
        siblings,
        step_parents,
        stepchildren,
    )
    snap = view.snap
    summary = snap.summary(person_id)
    research = await research_data(db, snap, {person_id})
    by_id = {event.id: event for event in view.events.values()}
    events = _page_events(view, by_id, person_id, own, partner_families)
    own_facts = set(snap.fact_events(person_id))
    places = _page_places(view, by_id, events, own_facts)
    names = snap.names.get(person_id, [])
    relatives = {
        "parents": _parents(view, rows, person_id),
        "step_parents": _step_parents(view, rows, step_parents),
        "families": _partner_families(view, rows, person_id, partner_families, stepchildren),
        "siblings": _siblings(view, siblings),
    }
    return {
        **summary,
        "names": [_name_out(view, name) for name in names],
        "living_override": person.living_override,
        "living_derived": snap.living_derived(person_id),
        "oldest_line": snap.oldest_line(person_id),
        "biography": person.biography,
        "events": events,
        "relatives": relatives,
        "missing_parents": snap.missing_parents(person_id),
        "name_suggestions": name_hints(snap, research, person_id),
        "sex_hint": sex_hint(research, summary),
        "possible_duplicates": research.duplicates.get(person_id, []),
        "photo": photo_gap(snap, research, person_id),
        "suggestions": suggestions(snap, research, person_id),
        "places": [snap.places.ref(place_id) for place_id in places],
        "citations": view.citations.person(person_id),
        "sources": person_sources(view, person_id, events, names, own_facts),
        "media": view.media.of("person", person_id),
        "portrait": (
            portrait_out(snap.portraits[person_id]) if person_id in snap.portraits else None
        ),
        "created_at": person.created_at,
        "version": person.version,
    }


# -- the person page's parts, in the order ``person_page`` builds them ---------------------


async def _page_view(
    db: AsyncSession,
    workspace_id: UUID,
    person_id: UUID,
    rows: store.GraphRows,
    own: list[store.Participation],
    partner_families: list[FamilyNode],
    siblings: list[Sibling],
    step_parents: list[tuple[UUID, UUID, UUID]],
    stepchildren: dict[UUID, list[tuple[UUID, UUID]]],
) -> View:
    """Everything the page shows, loaded once: the person, the parents, siblings (and
    the parents they share), step-parents and stepchildren, the families around them."""

    graph = rows.graph
    shown = {
        person_id,
        *(parent.person_id for parent in graph.parents(person_id)),
        *(sibling.person_id for sibling in siblings),
        *(pid for sibling in siblings for pid in sibling.through),
        *(step_parent for step_parent, _parent, _family in step_parents),
        *(child for found in stepchildren.values() for child, _family in found),
    }
    own_names = (await store.load_names(db, workspace_id, {person_id})).get(person_id, [])
    return await load_view(
        db,
        workspace_id,
        person_ids=shown,
        family_ids={family.id for family in partner_families}
        | {family.id for family in graph.child_families(person_id)}
        | {family_id for _step_parent, _parent, family_id in step_parents},
        participations=own,
        rows=rows,
        name_ids={name.id for name in own_names},
        cited_people={person_id},
        media_people={person_id},
    )


def _page_events(
    view: View,
    by_id: dict[UUID, Event],
    person_id: UUID,
    own: list[store.Participation],
    partner_families: list[FamilyNode],
) -> list[dict]:
    """The person's own events, then their families' (each once), in a life's order."""

    snap = view.snap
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
    # A life's frame within each year: birth first, death and burial last.
    events.sort(
        key=lambda item: store.life_order(
            by_id[item["id"]], own=item["role"] == "principal" and item["family"] is None
        )
    )
    return events


def _page_places(
    view: View, by_id: dict[UUID, Event], events: list[dict], own_facts: set[UUID]
) -> list[UUID]:
    """The settlements of the person's own facts, in the events' order, each once."""

    snap = view.snap
    places: list[UUID] = []
    for event in events:
        place_id = by_id[event["id"]].place_id
        if event["id"] not in own_facts or place_id not in snap.places:
            continue
        settlement = snap.places.settlement_of(place_id)
        if settlement not in places:
            places.append(settlement)
    return places


def _sex(view: View, pid: UUID | None) -> str | None:
    snap = view.snap
    return snap.people[pid].sex if pid is not None and pid in snap.people else None


def _kind_of(view: View, rows: store.GraphRows, family_id: UUID) -> str:
    """The kind the family is shown as: the English row's and the Ukrainian words' one."""
    return view.family_dates.kind(family_id, rows.families[family_id].kind)


def _parents(view: View, rows: store.GraphRows, person_id: UUID) -> list[dict]:
    snap = view.snap
    return [
        {
            "family_id": family.id,
            "kind": _kind_of(view, rows, family.id),
            "parents": [
                {
                    "person": snap.summary(partner_id),
                    "relation": family.link(person_id).relation_to(slot),  # type: ignore[union-attr]
                    "role_uk": relatives_uk.parent(
                        _sex(view, partner_id),
                        family.link(person_id).relation_to(slot),  # type: ignore[union-attr]
                    ),
                }
                for slot, partner_id in ((1, family.partner1_id), (2, family.partner2_id))
                if partner_id is not None
            ],
            "citations": view.citations.link(family.id, person_id),
        }
        for family in rows.graph.child_families(person_id)
    ]


def _step_parents(
    view: View, rows: store.GraphRows, step_parents: list[tuple[UUID, UUID, UUID]]
) -> list[dict]:
    snap = view.snap
    return [
        {
            "person": snap.summary(step_parent),
            "parent": snap.summary(parent_id),
            "family_id": family_id,
            "kind": _kind_of(view, rows, family_id),
            "ended": view.family_dates.ended(family_id),
            "role_uk": relatives_uk.step_parent(_sex(view, step_parent)),
            "link_uk": relatives_uk.step_parent_link(
                _sex(view, step_parent),
                _sex(view, parent_id),
                _kind_of(view, rows, family_id),
                view.family_dates.ended(family_id),
            ),
        }
        for step_parent, parent_id, family_id in step_parents
    ]


def _partner_families(
    view: View,
    rows: store.GraphRows,
    person_id: UUID,
    partner_families: list[FamilyNode],
    stepchildren: dict[UUID, list[tuple[UUID, UUID]]],
) -> list[dict]:
    snap = view.snap
    return [
        {
            "family_id": family.id,
            "kind": _kind_of(view, rows, family.id),
            "partner": view.summary(family.other_partner(person_id)),
            "partner_role_uk": relatives_uk.partner(
                _sex(view, family.other_partner(person_id)), _kind_of(view, rows, family.id)
            )
            if family.other_partner(person_id) is not None
            else None,
            "marriage": view.family_dates.date(family.id, "marriage"),
            "divorce": view.family_dates.date(family.id, "divorce"),
            "ended": view.family_dates.ended(family.id),
            "children": [
                {
                    "person": snap.summary(link.child_id),
                    "relation": link.relation_to(family.slot_of(person_id) or 1),
                    "role_uk": relatives_uk.child(
                        _sex(view, link.child_id), link.relation_to(family.slot_of(person_id) or 1)
                    ),
                    "other_relation": link.relation_to(3 - (family.slot_of(person_id) or 1))
                    if family.other_partner(person_id) is not None
                    else None,
                    "position": link.position,
                    "citations": view.citations.link(family.id, link.child_id),
                }
                for link in family.children
            ],
            "stepchildren": [
                {
                    "person": snap.summary(child_id),
                    "family_id": child_family,
                    "role_uk": relatives_uk.stepchild(_sex(view, child_id)),
                    "link_uk": relatives_uk.stepchild_link(
                        _sex(view, child_id),
                        _sex(view, family.other_partner(person_id)),
                        _kind_of(view, rows, family.id),
                        view.family_dates.ended(family.id),
                    ),
                }
                for child_id, child_family in stepchildren[family.id]
            ],
            "citations": view.citations.family(family.id),
        }
        for family in partner_families
    ]


def _siblings(view: View, siblings: list[Sibling]) -> list[dict]:
    snap = view.snap
    return [
        {
            "person": snap.summary(sibling.person_id),
            "kind": sibling.kind,
            "family_id": sibling.family_id,
            "through": [snap.summary(pid) for pid in sibling.through],
            "role_uk": relatives_uk.sibling(
                _sex(view, sibling.person_id),
                sibling.kind,
                [_sex(view, pid) for pid in sibling.through],
            ),
        }
        for sibling in siblings
    ]


def _name_out(view: View, name: PersonName) -> dict:
    return {
        "id": name.id,
        "position": name.position,
        "type": name.type,
        "given": name.given,
        "call_name": name.call_name,
        "patronymic": name.patronymic,
        "surname": name.surname,
        "prefix": name.prefix,
        "suffix": name.suffix,
        "nickname": name.nickname,
        "note": name.note,
        "script": name_script(name),
        "display": name_display(name),
        "citations": view.citations.name(name.id),
        "proof": proof_state(
            conflicting=False, cited=bool(view.citations.rows_for("name", name.id))
        ),
    }


def person_sources(
    view: View, person_id: UUID, events: list[dict], names: list, own_events: set[UUID]
) -> list[dict]:
    """The sources cited for the person's own facts, in order of the first
    fact each supports: events by date, then names, families, links as a
    child, the person in general. Events where the person is only a witness,
    godparent or the like are left out, by the same rule as ``sourced``."""

    graph = view.graph
    facts: list[tuple[str, list]] = []
    for event in events:
        if event["id"] not in own_events:
            continue
        facts.append(
            (view.event_fact_label(event["id"]), view.citations.rows_for("event", event["id"]))
        )
    for name in names:
        facts.append((f"Name · {name_display(name)}", view.citations.rows_for("name", name.id)))
    for family in graph.partner_families(person_id):
        facts.append(
            (
                f"Family · {view.family_name(family.id)}",
                view.citations.rows_for("family", family.id),
            )
        )
    for family in graph.child_families(person_id):
        facts.append(
            (
                f"Child of {view.family_name(family.id)}",
                view.citations.rows_for("child", (family.id, person_id)),
            )
        )
    facts.append(("Person", view.citations.rows_for("person", person_id)))
    found: dict[UUID, dict] = {}
    for label, rows in facts:
        for row in rows:
            entry = found.setdefault(
                row.source.id,
                {"source": source_ref(row.source, row.repository), "supports": [], "citations": 0},
            )
            entry["citations"] += 1
            if label not in entry["supports"]:
                entry["supports"].append(label)
    return list(found.values())


async def family_page(db: AsyncSession, workspace_id: UUID, family_id: UUID) -> dict:
    await store.get_family(db, workspace_id, family_id)
    view = await load_view(db, workspace_id, family_ids={family_id})
    return view.family(family_id)


async def event_page(db: AsyncSession, workspace_id: UUID, event_id: UUID) -> dict:
    view = await load_view(db, workspace_id, event_ids={event_id})
    return view.event(event_id)


async def event_with_families(db: AsyncSession, workspace_id: UUID, event_id: UUID) -> dict:
    """The event's own page: the event, and each family taking part with its partners."""
    view = await load_view(db, workspace_id, event_ids={event_id})
    family_ids = [
        participant.family_id
        for participant in sorted(view.participants.get(event_id, []), key=lambda p: p.position)
        if participant.family_id is not None
    ]
    families = [
        {
            "id": family_id,
            "partners": [view.summary(pid) for pid in view.graph.families[family_id].partners],
        }
        for family_id in family_ids
        if family_id in view.graph.families
    ]
    return {**view.event(event_id), "families": families}
