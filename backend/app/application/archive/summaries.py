"""The one presenter of a person's derived summary, used by every endpoint.

A ``Snapshot`` loads the family graph and, for the people it will show, their
names, their principal events, their families' events, the births of the
relatives that bound whether they are living (descendants up to seven
generations down, partners and siblings) and which facts have a citation.
"""

from __future__ import annotations

import asyncio
import weakref
from collections import OrderedDict, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import clock
from app.application.archive import store
from app.application.archive.citations import CitedTargets, load_cited
from app.application.archive.places import PlaceIndex, load_places
from app.application.archive.presenters import date_out
from app.application.media import reads as media_reads
from app.application.media.presenters import portrait_url
from app.domain import names as name_rules
from app.domain import people as people_rules
from app.domain.dates import GenealogicalDate
from app.domain.people import EventFact, RelativeBirth, RelativeBirths
from db import revisions
from db.models import Event, Person, PersonName, Portrait

# A partial snapshot reads its people by id; past this many it reads the
# whole workspace instead.
PARTIAL_SNAPSHOT_LIMIT = 2000
# Whole-archive snapshots kept between requests, by (workspace, revision, viewer's
# day): People and Dashboard read every summary, and a kept snapshot keeps the
# summaries it already worked out. A few, for a few archives and time zones, and only
# as many as hold ``KEPT_PEOPLE`` between them (the newest whatever its size): one takes
# tens of megabytes per thousand people. An archive's outdated ones go at once.
_KEPT: OrderedDict[tuple, Snapshot] = OrderedDict()
KEPT_SNAPSHOTS = 4
KEPT_PEOPLE = 10_000
# One whole-archive snapshot is built at a time (a lock per event loop): a page asks for
# several at once, and each would hold the archive again.
_BUILDING: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


@dataclass
class Snapshot:
    rows: store.GraphRows
    people: dict[UUID, Person]
    names: dict[UUID, list[PersonName]]
    facts: dict[UUID, list[EventFact]]
    today: date
    family_events: dict[UUID, list[Event]] = field(default_factory=dict)
    cited: CitedTargets = field(default_factory=CitedTargets)
    places: PlaceIndex = field(default_factory=lambda: PlaceIndex({}, {}, {}, clock.today()))
    portraits: dict[UUID, Portrait] = field(default_factory=dict)
    # Every principal participation read (the whole archive's, when it is whole).
    principals: list = field(default_factory=list)
    # Those of the families (each family's events, with its participation).
    family_parts: dict[UUID, list[store.Participation]] = field(default_factory=dict)
    workspace_id: UUID | None = None
    # Research's data for everyone in the snapshot (``suggestions.research_data``).
    research: Any = None
    _cache: dict[UUID, dict] = field(default_factory=dict)
    _relatives: dict[UUID, RelativeBirths] = field(default_factory=dict)

    @property
    def graph(self):
        return self.rows.graph

    def relatives_for_living(self, person_id: UUID) -> set[UUID]:
        """Everyone whose birth can bound whether the person is living, and
        whose births a new ancestor of theirs would inherit."""

        graph = self.graph
        return {
            *(
                pid
                for pid, _depth in graph.descendant_generations(
                    person_id, people_rules.DESCENDANT_GENERATIONS
                )
            ),
            *graph.partner_ids(person_id),
            *(sibling.person_id for sibling in graph.siblings(person_id)),
        }

    def birth_date(self, person_id: UUID):
        birth = people_rules.preferred(self.facts.get(person_id, []), "birth")
        return birth.date if birth else None

    def death_date(self, person_id: UUID):
        death = people_rules.preferred(self.facts.get(person_id, []), "death")
        return death.date if death else None

    def relative_births(self, person_id: UUID) -> RelativeBirths:
        """One walk down the loaded graph per person (cached)."""

        if person_id in self._relatives:
            return self._relatives[person_id]
        graph = self.graph
        relatives = RelativeBirths(
            descendants=[
                RelativeBirth(self.birth_date(pid), pid, depth)
                for pid, depth in graph.descendant_generations(
                    person_id, people_rules.DESCENDANT_GENERATIONS
                )
            ],
            partners=[
                RelativeBirth(self.birth_date(pid), pid) for pid in graph.partner_ids(person_id)
            ],
            siblings=[
                RelativeBirth(self.birth_date(s.person_id), s.person_id)
                for s in graph.siblings(person_id)
            ],
        )
        self._relatives[person_id] = relatives
        return relatives

    def vitals(self, person_id: UUID) -> people_rules.Vitals:
        person = self.people[person_id]
        return people_rules.vitals(
            self.facts.get(person_id, []),
            person.living_override,
            lambda: self.relative_births(person_id),
            self.today,
        )

    def living_derived(self, person_id: UUID) -> dict:
        """What the records say about the person being alive, ignoring the
        override."""

        evidence = people_rules.living_evidence(
            self.facts.get(person_id, []), lambda: self.relative_births(person_id), self.today
        )
        return {
            "living": evidence.living,
            "reason": evidence.reason,
            "year": evidence.year,
            "relative": self._person_ref(evidence.relative),
            "relation": evidence.relation,
            "generations": evidence.generations,
            "date": evidence.date.display if evidence.date is not None else None,
        }

    def oldest_line(self, person_id: UUID) -> dict | None:
        line = people_rules.oldest_line(
            self.birth_date(person_id),
            self.relative_births(person_id).descendants,
            self.today,
            ref=person_id,
        )
        if line is None:
            return None
        return {
            "person": self._person_ref(line.ref),
            "year": line.year,
            "generations": line.generations,
            "date": line.date.display,
            "latest": line.latest,
        }

    def conflicting_event_ids(self, person_id: UUID) -> set[UUID]:
        return {
            event.id  # type: ignore[attr-defined]
            for event in people_rules.conflicting_refs(self.facts.get(person_id, []))
        }

    def fact_events(self, person_id: UUID) -> dict[UUID, Event]:
        """The person's own events (as a principal) and their families'."""

        found: dict[UUID, Event] = {
            fact.ref.id: fact.ref  # type: ignore[union-attr]
            for fact in self.facts.get(person_id, [])
        }
        for family in self.graph.partner_families(person_id):
            for event in self.family_events.get(family.id, []):
                found.setdefault(event.id, event)
        return found

    def sources_state(self, person_id: UUID) -> dict:
        cited = self.cited
        names = self.names.get(person_id, [])
        events = self.fact_events(person_id)
        unsourced_events = sum(1 for event_id in events if event_id not in cited.events)
        unsourced_names = sum(1 for name in names if name.id not in cited.names)
        sourced = (
            person_id in cited.people
            or unsourced_names < len(names)
            or unsourced_events < len(events)
            or any(family.id in cited.families for family in self.graph.partner_families(person_id))
            or any(
                (family.id, person_id) in cited.links
                for family in self.graph.child_families(person_id)
            )
        )
        return {
            "sourced": sourced,
            "unsourced_events": unsourced_events,
            "unsourced_names": unsourced_names,
        }

    def _person_ref(self, person_id: object) -> dict | None:
        if not isinstance(person_id, UUID):
            return None
        return {"id": person_id, "display_name": self.display_name(person_id)}

    def display_name(self, person_id: UUID) -> str:
        names = self.names.get(person_id, [])
        if not names:
            return "Unknown"
        primary = names[0]
        return name_display(primary)

    def portrait(self, person_id: UUID) -> str | None:
        """The person's portrait url; None: the placeholder."""
        found = self.portraits.get(person_id)
        return portrait_url(found) if found is not None else None

    def photo_gap(
        self, person_id: UUID, photos: dict[UUID, list[GenealogicalDate | None]]
    ) -> str | None:
        """Research's Photo gap (``people_rules.PHOTO_RULE``); ``photos`` from
        ``media_reads.photo_dates``."""

        return people_rules.photo_gap(
            living=self.summary(person_id)["living"],
            birth=self.birth_date(person_id),
            death=self.death_date(person_id),
            photos=photos.get(person_id, []),
            today=self.today,
        )

    def missing_parents(self, person_id: UUID) -> dict:
        """The person's birth family, how many parents it lacks, and which of
        father and mother to offer: with a parent missing the family holds at
        most one partner, and each slot is offered unless that partner is of
        its sex. Its partners must be in the snapshot."""

        family, missing = self.graph.missing_parents(person_id)
        sexes = {self.people[pid].sex for pid in family.partners} if family else set()
        return {
            "family_id": family.id if family else None,
            "missing": missing,
            "father": bool(missing) and "male" not in sexes,
            "mother": bool(missing) and "female" not in sexes,
        }

    def summary(self, person_id: UUID) -> dict:
        if person_id in self._cache:
            return self._cache[person_id]
        person = self.people[person_id]
        names = self.names.get(person_id, [])
        primary = names[0] if names else None
        vitals = self.vitals(person_id)
        summary = {
            "id": person.id,
            "display_name": self.display_name(person_id),
            "given": primary.given if primary else None,
            "call_name": primary.call_name if primary else None,
            "patronymic": primary.patronymic if primary else None,
            "surname": primary.surname if primary else None,
            "birth_surname": birth_surname(names),
            "other_names": [
                {"type": name.type, "script": name_script(name), "display": name_display(name)}
                for name in names[1:]
            ],
            "display_script": name_script(primary) if primary else None,
            "sex": person.sex,
            "living": vitals.living,
            "lifespan": vitals.lifespan,
            "birth": self._vital(vitals.birth),
            "death": self._vital(vitals.death),
            "approx": vitals.approx,
            "conflict": bool(vitals.conflicts),
            "conflicts": vitals.conflicts,
            "occupation": vitals.occupation,
            "age": vitals.age,
            "age_at_death": vitals.age_at_death,
            **self.sources_state(person_id),
            "portrait_url": self.portrait(person_id),
            "updated_at": person.updated_at,
        }
        self._cache[person_id] = summary
        return summary

    def _vital(self, fact: EventFact | None) -> dict | None:
        if fact is None:
            return None
        event: Event = fact.ref  # type: ignore[assignment]
        return {
            "event_id": event.id,
            "date": date_out(fact.date),
            "place": self.places.of(event),
            "place_text": event.place_text,
        }


def name_script(name: PersonName) -> str:
    return name_rules.script(
        (name.given, name.patronymic, name.surname, name.nickname, name.prefix, name.suffix)
    )


def name_display(name: PersonName) -> str:
    return name_rules.full_name(name.given, name.patronymic, name.surname, name.suffix)


def birth_surname(names: list[PersonName]) -> str:
    """The birth family's surname: the first birth name in the primary name's
    script, else the primary's own surname, unless the primary is a married name
    ("unknown"). It feeds the quiet "née" line and the person page's "<Surname>
    family" eyebrow, and stands in for the shown surname when the primary has
    none; names are otherwise shown by the primary."""

    if not names:
        return "unknown"
    primary = names[0]
    script = name_script(primary)
    for name in names:
        if name.type == "birth" and name_script(name) == script:
            return name.surname or "unknown"
    if primary.type == "married":
        return "unknown"
    return primary.surname or "unknown"


def facts_from(participations: Iterable[store.Participation]) -> dict[UUID, list[EventFact]]:
    facts: dict[UUID, list[EventFact]] = defaultdict(list)
    for order, item in enumerate(participations):
        person_id = item.participant.person_id
        if person_id is None or item.participant.role != "principal":
            continue
        event = item.event
        facts[person_id].append(
            EventFact(
                type=event.type,
                date=store.event_date(event),
                preferred=item.participant.preferred,
                description=event.description,
                order=order,
                ref=event,
            )
        )
    return facts


def kept_snapshot(workspace_id: UUID, today: date | None = None) -> Snapshot | None:
    """The whole archive's snapshot if one is kept for its revision and the day; never
    builds one."""

    return _KEPT.get((workspace_id, revisions.revision(workspace_id), today or clock.today()))


def forget_kept(workspace_id: UUID | None = None) -> None:
    """Drop the archive's kept snapshots that are out of date; without an archive, all."""

    current = None if workspace_id is None else revisions.revision(workspace_id)
    for key in list(_KEPT):
        if workspace_id is None or key[0] == workspace_id and key[1] != current:
            del _KEPT[key]


def _keep(key: tuple, built: Snapshot) -> None:
    if key[1] != revisions.revision(key[0]):
        return  # the archive changed while this was read
    _KEPT[key] = built
    while len(_KEPT) > 1 and (
        len(_KEPT) > KEPT_SNAPSHOTS
        or sum(len(kept.people) for kept in _KEPT.values()) > KEPT_PEOPLE
    ):
        _KEPT.popitem(last=False)


async def snapshot(
    db: AsyncSession,
    workspace_id: UUID,
    person_ids: Iterable[UUID] | None = None,
    *,
    rows: store.GraphRows | None = None,
    today: date | None = None,
) -> Snapshot:
    """What summaries of ``person_ids`` (everyone when None) need.

    The whole archive's (no ``person_ids``, no ``rows``) is kept until the archive
    changes or the viewer's day does (``revisions``); its rows are read-only."""

    if person_ids is not None or rows is not None:
        return await _build(db, workspace_id, person_ids, rows, today)
    today = today or clock.today()
    if (kept := _kept(workspace_id, today)) is not None:
        return kept
    # Connected before it waits: the one that builds must never need a connection that
    # those waiting for it hold.
    await db.connection()
    async with _BUILDING.setdefault(asyncio.get_running_loop(), asyncio.Lock()):
        if (kept := _kept(workspace_id, today)) is not None:
            return kept
        forget_kept(workspace_id)
        # Taken before anything is read: a write committed meanwhile makes it stale.
        key = (workspace_id, revisions.revision(workspace_id), today)
        built = await _build(db, workspace_id, None, None, today)
        _keep(key, built)
        return built


def _kept(workspace_id: UUID, today: date) -> Snapshot | None:
    key = (workspace_id, revisions.revision(workspace_id), today)
    kept = _KEPT.get(key)
    if kept is not None:
        _KEPT.move_to_end(key)
    return kept


async def _build(
    db: AsyncSession,
    workspace_id: UUID,
    person_ids: Iterable[UUID] | None,
    rows: store.GraphRows | None,
    today: date | None,
) -> Snapshot:
    rows = rows or await store.load_graph(db, workspace_id)
    statement = select(Person).where(Person.workspace_id == workspace_id)
    needed: set[UUID] | None = None
    if person_ids is not None:
        targets = set(person_ids)
        needed = set(targets)
        partial = Snapshot(rows, {}, {}, {}, today or clock.today())
        for person_id in targets:
            needed |= partial.relatives_for_living(person_id)
        if len(needed) > PARTIAL_SNAPSHOT_LIMIT:
            needed = None  # cheaper (and within bind-parameter limits) to read everyone
        else:
            statement = statement.where(Person.id.in_(needed))
    people = {
        person.id: person
        for person in (
            await db.execute(statement.execution_options(populate_existing=True))
        ).scalars()
    }
    names = await store.load_names(db, workspace_id, None if needed is None else set(people))
    partner_families = (
        None
        if needed is None
        else {family.id for pid in people for family in rows.graph.partner_families(pid)}
    )
    participations = await store.load_participations(
        db,
        workspace_id,
        person_ids=None if needed is None else set(people),
        family_ids=partner_families,
        principal_only=True,
    )
    family_events: dict[UUID, list[Event]] = defaultdict(list)
    family_parts: dict[UUID, list[store.Participation]] = defaultdict(list)
    for item in participations:
        if item.participant.family_id is not None:
            family_events[item.participant.family_id].append(item.event)
            family_parts[item.participant.family_id].append(item)
    today = today or clock.today()
    return Snapshot(
        rows,
        people,
        names,
        facts_from(participations),
        today,
        family_events=family_events,
        cited=await load_cited(db, workspace_id),
        places=await load_places(db, workspace_id, today),
        portraits=await media_reads.portraits_by_person(db, workspace_id),
        principals=participations,
        family_parts=family_parts,
        workspace_id=workspace_id,
    )
