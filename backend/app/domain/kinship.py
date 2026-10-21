"""Kinship: what one person is to another, the coefficient of relationship and
the chain the name describes. Pure: works on ``FamilyGraph`` plus each person's
sex and each family's kind and ending."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from fractions import Fraction
from uuid import UUID

from app.domain.graph import FamilyGraph


@dataclass(frozen=True)
class Kinship:
    name: str
    coefficient: Fraction = Fraction(0)

    @property
    def blood(self) -> bool:
        return self.coefficient > 0


@dataclass(frozen=True)
class PathLink:
    from_id: UUID
    to_id: UUID
    kind: str  # what ``to_id`` is of ``from_id``: parent, child or partner
    family_id: UUID


@dataclass(frozen=True)
class KinPath:
    kinship: Kinship | None
    people: list[UUID] = field(default_factory=list)
    links: list[PathLink] = field(default_factory=list)


class KinshipEngine:
    def __init__(
        self,
        graph: FamilyGraph,
        sex: Mapping[UUID, str],
        family_kinds: Mapping[UUID, str],
        ended: Iterable[UUID] = (),
    ) -> None:
        self.graph = graph
        self.sex = sex
        self.family_kinds = family_kinds
        self.ended = set(ended)

    def relations(self, home: UUID, others: Iterable[UUID]) -> dict[UUID, Kinship | None]:
        return {other: None for other in others}

    def relation(self, home: UUID, other: UUID) -> Kinship | None:
        return self.relations(home, [other])[other]

    def path(self, start: UUID, end: UUID) -> KinPath:
        if start == end:
            return KinPath(None, [start], [])
        return KinPath(None)


__all__ = ["KinPath", "Kinship", "KinshipEngine", "PathLink"]
