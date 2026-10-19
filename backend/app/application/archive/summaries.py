"""The one presenter of a person's derived summary, used by every endpoint.

A ``Snapshot`` loads the family graph and, for the people it will show, their
names, their principal events and the births of the relatives that bound
whether they are living.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store
from app.application.archive.presenters import date_out
from app.domain import names as name_rules
from app.domain import people as people_rules
from app.domain.people import EventFact, RelativeBirths
from db.models import Event, Person, PersonName


def today_utc() -> date:
    return datetime.now(UTC).date()


@dataclass
class Snapshot:
    rows: store.GraphRows
    people: dict[UUID, Person]
    names: dict[UUID, list[PersonName]]
    facts: dict[UUID, list[EventFact]]
    today: date
    _cache: dict[UUID, dict] = field(default_factory=dict)

    @property
    def graph(self):
        return self.rows.graph

    def relatives_for_living(self, person_id: UUID) -> set[UUID]:
        graph = self.graph
        return {
            *graph.children_ids(person_id),
            *graph.partner_ids(person_id),
            *(sibling.person_id for sibling in graph.siblings(person_id)),
        }

    def birth_date(self, person_id: UUID):
        birth = people_rules.preferred(self.facts.get(person_id, []), "birth")
        return birth.date if birth else None

    def vitals(self, person_id: UUID) -> people_rules.Vitals:
        person = self.people[person_id]
        graph = self.graph
        relatives = RelativeBirths(
            children=[self.birth_date(pid) for pid in graph.children_ids(person_id)],
            partners=[self.birth_date(pid) for pid in graph.partner_ids(person_id)],
            siblings=[self.birth_date(s.person_id) for s in graph.siblings(person_id)],
        )
        return people_rules.vitals(
            self.facts.get(person_id, []), person.living_override, relatives, self.today
        )

    def display_name(self, person_id: UUID) -> str:
        names = self.names.get(person_id, [])
        if not names:
            return "Unknown"
        primary = names[0]
        return name_rules.full_name(primary.given, primary.patronymic, primary.surname)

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
            "patronymic": primary.patronymic if primary else None,
            "surname": primary.surname if primary else None,
            "birth_surname": birth_surname(names),
            "other_names": [
                {"type": name.type, "script": name_script(name), "display": name_display(name)}
                for name in names[1:]
            ],
            "sex": person.sex,
            "living": vitals.living,
            "lifespan": vitals.lifespan,
            "birth": _vital(vitals.birth),
            "death": _vital(vitals.death),
            "approx": vitals.approx,
            "conflict": bool(vitals.conflicts),
            "conflicts": vitals.conflicts,
            "occupation": vitals.occupation,
            "age": vitals.age,
            "age_at_death": vitals.age_at_death,
            "updated_at": person.updated_at,
        }
        self._cache[person_id] = summary
        return summary


def _vital(fact: EventFact | None) -> dict | None:
    if fact is None:
        return None
    event: Event = fact.ref  # type: ignore[assignment]
    return {"event_id": event.id, "date": date_out(fact.date), "place_text": event.place_text}


def name_script(name: PersonName) -> str:
    return name_rules.script(
        (name.given, name.patronymic, name.surname, name.nickname, name.prefix, name.suffix)
    )


def name_display(name: PersonName) -> str:
    return name_rules.full_name(name.given, name.patronymic, name.surname)


def birth_surname(names: list[PersonName]) -> str:
    """Tree nodes show the birth surname of a married woman: the first birth
    name in the primary name's script, else the primary's own surname."""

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


async def snapshot(
    db: AsyncSession,
    workspace_id: UUID,
    person_ids: Iterable[UUID] | None = None,
    *,
    rows: store.GraphRows | None = None,
    today: date | None = None,
) -> Snapshot:
    """What summaries of ``person_ids`` (everyone when None) need."""

    rows = rows or await store.load_graph(db, workspace_id)
    statement = select(Person).where(Person.workspace_id == workspace_id)
    needed: set[UUID] | None = None
    if person_ids is not None:
        targets = set(person_ids)
        needed = set(targets)
        partial = Snapshot(rows, {}, {}, {}, today or today_utc())
        for person_id in targets:
            needed |= partial.relatives_for_living(person_id)
        statement = statement.where(Person.id.in_(needed))
    people = {
        person.id: person
        for person in (
            await db.execute(statement.execution_options(populate_existing=True))
        ).scalars()
    }
    names = await store.load_names(db, workspace_id, None if needed is None else set(people))
    participations = await store.load_participations(
        db,
        workspace_id,
        person_ids=None if needed is None else set(people),
        family_ids=None if needed is None else (),
        principal_only=True,
    )
    return Snapshot(rows, people, names, facts_from(participations), today or today_utc())
