"""Places with names and jurisdictions that change over time (Gramps'
dated place hierarchy).

A place has names and parents, each valid over a range of days (open on
either side, or always). What a place was called "then" is its name valid on
that day joined with the names of the places it lay in on that day:
"Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia" in 1921, "…, Myrhorod
raion, Poltava oblast" today.

Rules:

- Several names valid on a day: a dated one beats an undated one, of dated
  ones the one whose range started last wins, then the first listed.
- No name valid on a day (a gap): the last name that ended before it, else
  the first that starts after it. A place always has a name.
- Parents follow the same rule while one is valid; in a gap the chain stops
  there (the jurisdiction then is not known), it is never guessed.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

PLACE_TYPES = (
    "country",
    "region",
    "district",
    "settlement",
    "parish",
    "building",
    "cemetery",
    "other",
)
# A chain longer than this is cut (only a corrupt hierarchy gets there).
MAX_DEPTH = 16


@dataclass(frozen=True)
class Dated:
    """A name or a parent link, valid from ``earliest`` to ``latest`` (days,
    proleptic Gregorian; ``None`` is open on that side)."""

    id: UUID
    position: int
    earliest: date | None
    latest: date | None

    def holds(self, day: date) -> bool:
        return (self.earliest is None or self.earliest <= day) and (
            self.latest is None or day <= self.latest
        )


@dataclass(frozen=True)
class Name(Dated):
    name: str = ""
    lang: str | None = None


@dataclass(frozen=True)
class Link(Dated):
    parent_id: UUID | None = None


@dataclass
class PlaceNode:
    id: UUID
    type: str
    names: list[Name] = field(default_factory=list)
    parents: list[Link] = field(default_factory=list)


def _valid_rank(item: Dated) -> tuple:
    # Dated first, then the latest start (an open start is the oldest), then
    # the first listed.
    undated = item.earliest is None and item.latest is None
    return (undated, -(item.earliest or date.min).toordinal(), item.position)


def valid_on[T: Dated](items: Sequence[T], day: date) -> T | None:
    """The item valid on ``day``, or ``None``."""

    valid = [item for item in items if item.holds(day)]
    return min(valid, key=_valid_rank) if valid else None


def name_on(names: Sequence[Name], day: date) -> Name | None:
    """The name valid on ``day``; in a gap the nearest one (see the module)."""

    found = valid_on(names, day)
    if found is not None or not names:
        return found
    before = [name for name in names if name.latest is not None and name.latest < day]
    if before:
        return min(before, key=lambda name: (-name.latest.toordinal(), name.position))  # type: ignore[union-attr]
    return min(names, key=lambda name: ((name.earliest or date.min), name.position))


class Places:
    """Every place of a workspace, for names and chains on any day."""

    def __init__(self, nodes: Iterable[PlaceNode]) -> None:
        self.nodes: dict[UUID, PlaceNode] = {node.id: node for node in nodes}
        # parent -> its children with the link, built once: a page of the list asks
        # every place for the places inside it.
        self._children: dict[UUID, list[tuple[UUID, Link]]] = {}
        for node in self.nodes.values():
            for link in node.parents:
                self._children.setdefault(link.parent_id, []).append((node.id, link))

    def __contains__(self, place_id: object) -> bool:
        return place_id in self.nodes

    def name(self, place_id: UUID, day: date) -> str:
        found = name_on(self.nodes[place_id].names, day)
        return found.name if found else "Unnamed place"

    def parent(self, place_id: UUID, day: date) -> UUID | None:
        link = valid_on(self.nodes[place_id].parents, day)
        return link.parent_id if link is not None and link.parent_id in self.nodes else None

    def chain(self, place_id: UUID, day: date) -> list[UUID]:
        """The place and the places it lay in on ``day``, innermost first."""

        found: list[UUID] = []
        current: UUID | None = place_id
        while current is not None and current not in found and len(found) < MAX_DEPTH:
            found.append(current)
            current = self.parent(current, day)
        return found

    def full_name(self, place_id: UUID, day: date) -> str:
        return ", ".join(self.name(pid, day) for pid in self.chain(place_id, day))

    def ancestors(self, place_id: UUID) -> set[UUID]:
        """Every place it lies in at any time."""

        seen: set[UUID] = set()
        stack = [place_id]
        while stack:
            for link in self.nodes[stack.pop()].parents:
                parent = link.parent_id
                if parent is not None and parent in self.nodes and parent not in seen:
                    seen.add(parent)
                    stack.append(parent)
        return seen

    def children(self, place_id: UUID) -> list[tuple[UUID, Link]]:
        return list(self._children.get(place_id, ()))


def would_cycle(places: Places, place_id: UUID, parent_ids: Iterable[UUID]) -> UUID | None:
    """The first parent that would put the place inside itself, if any."""

    for parent_id in parent_ids:
        if parent_id == place_id or (
            parent_id in places and place_id in places.ancestors(parent_id)
        ):
            return parent_id
    return None
