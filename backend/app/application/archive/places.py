"""A workspace's places, loaded once per request, and the one presenter of a
place as of a record's date (``place_at``) or today (``place_ref``)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from itertools import combinations
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain import places as place_rules
from app.domain.places import Link, Name, PlaceNode
from db.models import Event, Place, PlaceName, PlaceParent, Source


def record_day(record: Event | Source) -> date | None:
    """The day a record's places are named as of: a day the date can fall on.
    "bef. 1919" is named as of the end of 1918 and "aft. 1918" as of the start of
    1919 (their sort days lie outside their bounds); anything else as of its
    sort day (the start). None without a date."""

    if record.date_qualifier == "before" and record.date_latest is not None:
        return record.date_latest
    if record.date_qualifier == "after" and record.date_earliest is not None:
        return record.date_earliest
    key = record.date_sort_key
    return date.fromordinal(key // 10) if key is not None else None


class PlaceIndex:
    def __init__(
        self,
        rows: dict[UUID, Place],
        names: dict[UUID, list[PlaceName]],
        links: dict[UUID, list[PlaceParent]],
        today: date,
    ) -> None:
        self.rows = rows
        self.name_rows = names
        self.link_rows = links
        self.today = today
        self._by_name: dict[str, set[UUID]] | None = None
        self.places = place_rules.Places(
            PlaceNode(
                id=place.id,
                type=place.type,
                names=[
                    Name(
                        row.id, row.position, row.date_earliest, row.date_latest, row.name, row.lang
                    )
                    for row in names.get(place.id, [])
                ],
                parents=[
                    Link(row.id, row.position, row.date_earliest, row.date_latest, row.parent_id)
                    for row in links.get(place.id, [])
                ],
            )
            for place in rows.values()
        )

    def __contains__(self, place_id: object) -> bool:
        return place_id in self.rows

    def name(self, place_id: UUID, day: date | None = None) -> str:
        return self.places.name(place_id, day or self.today)

    def full_name(self, place_id: UUID, day: date | None = None) -> str:
        return self.places.full_name(place_id, day or self.today)

    def ref(self, place_id: UUID) -> dict:
        return {
            "id": place_id,
            "type": self.rows[place_id].type,
            "name": self.name(place_id),
            "full_name": self.full_name(place_id),
        }

    def at(self, place_id: UUID | None, day: date | None) -> dict | None:
        if place_id is None or place_id not in self.rows:
            return None
        return {
            "id": place_id,
            "type": self.rows[place_id].type,
            "name": self.name(place_id, day),
            "name_today": self.name(place_id),
            "name_then": self.full_name(place_id, day),
            "name_now": self.full_name(place_id),
            "settlement": self.settlement_name(place_id, day),
        }

    def of(self, record: Event | Source) -> dict | None:
        return self.at(record.place_id, record_day(record))

    def settlement_of(self, place_id: UUID, day: date | None = None) -> UUID:
        """The settlement a church, a cemetery or a building lies in on ``day``,
        today without one (the place itself when it is one, or lies in none)."""

        for candidate in self.places.chain(place_id, day or self.today):
            if self.rows[candidate].type == "settlement":
                return candidate
        return place_id

    def settlement_name(self, place_id: UUID, day: date | None = None) -> str:
        """How a one-line list names a place: the settlement it lies in on ``day``
        (``settlement_of``), named then. When other settlements of the archive are
        or were called the same, with the fewest places above it that none of them
        lies in all of, nearer ones first ("Oleksandrivka, Kirovohrad oblast"; with
        another one in another raion of that oblast too, "Oleksandrivka, Oleksandrivka
        raion, Kirovohrad oblast"). A namesake in all the same places cannot be told
        from it and is left out."""

        day = day or self.today
        settlement = self.settlement_of(place_id, day)
        name = self.name(settlement, day)
        if self.rows[settlement].type != "settlement":
            return name
        rivals = self._settlements_called(name) - {settlement}
        if not rivals:
            return name
        above = [self.name(unit, day) for unit in self.places.chain(settlement, day)[1:]]
        own = {text.casefold() for text in above}
        chains = (
            {self.name(unit, day).casefold() for unit in self.places.chain(rival, day)[1:]}
            for rival in rivals
        )
        # A namesake that lies in every place this one does cannot be told from it.
        others = [names for names in chains if not own <= names]
        if not others:
            return name

        def parts(picked: Iterable[str]) -> bool:
            """Whether no other one lies in every picked place too."""
            keys = {text.casefold() for text in picked}
            return not any(keys <= names for names in others)

        # The fewest places that part it from all of them, the nearer ones first (all of
        # them always do).
        for size in range(1, len(above) + 1):
            for picked in combinations(above, size):
                if parts(picked):
                    return ", ".join([name, *picked])
        return name

    def _settlements_called(self, name: str) -> set[UUID]:
        if self._by_name is None:
            self._by_name = defaultdict(set)
            for place_id, place in self.rows.items():
                if place.type == "settlement":
                    for row in self.name_rows.get(place_id, []):
                        self._by_name[row.name.strip().casefold()].add(place_id)
        return self._by_name.get(name.strip().casefold(), set())

    def within(self, place_id: UUID) -> set[UUID]:
        """The place and every place that lies or lay in it."""

        found = {place_id}
        stack = [place_id]
        while stack:
            for child_id, _link in self.places.children(stack.pop()):
                if child_id not in found:
                    found.add(child_id)
                    stack.append(child_id)
        return found


async def load_places(db: AsyncSession, workspace_id: UUID, today: date) -> PlaceIndex:
    rows = {
        place.id: place
        for place in (
            await db.execute(
                select(Place)
                .where(Place.workspace_id == workspace_id)
                .execution_options(populate_existing=True)
            )
        ).scalars()
    }
    names: dict[UUID, list[PlaceName]] = defaultdict(list)
    links: dict[UUID, list[PlaceParent]] = defaultdict(list)
    if rows:
        for row in (
            await db.execute(
                select(PlaceName)
                .where(PlaceName.workspace_id == workspace_id)
                .order_by(PlaceName.place_id, PlaceName.position)
                .execution_options(populate_existing=True)
            )
        ).scalars():
            names[row.place_id].append(row)
        for row in (
            await db.execute(
                select(PlaceParent)
                .where(PlaceParent.workspace_id == workspace_id)
                .order_by(PlaceParent.place_id, PlaceParent.position)
                .execution_options(populate_existing=True)
            )
        ).scalars():
            links[row.place_id].append(row)
    return PlaceIndex(rows, names, links, today)
