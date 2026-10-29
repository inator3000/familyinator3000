"""The plan of an import's families: each family to write and its child links, worked out
from the file alone (``writer.plan_families``)."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.gedcom import mapping
from app.domain.gedcom.mapping import CitationRec


@dataclass
class ChildPlan:
    xref: str
    relation1: str
    relation2: str
    link: mapping.ChildOf | None
    # Evidence of a step link left out because this link already says it.
    extra_citations: list[CitationRec] = field(default_factory=list)

    def relation_to(self, slot: int) -> str:
        return self.relation1 if slot == 1 else self.relation2

    @property
    def citations(self) -> list[CitationRec]:
        return (self.link.citations if self.link is not None else []) + self.extra_citations


@dataclass
class RelationConflict:
    """Two FAM records of one couple disagree on how a child belongs to one of them:
    ``first`` is the first record's claim (kept unless the import was told otherwise),
    ``second`` the other's. Child and parent by their xrefs."""

    child: str
    parent: str
    first: str
    second: str


@dataclass
class FamilyPlan:
    family: mapping.FamilyRec
    partner1: str | None
    partner2: str | None
    children: list[ChildPlan]
    # Further FAM records with the same two partners, merged into this one.
    merged: list[mapping.FamilyRec] = field(default_factory=list)
    # A single-parent family made for the children a step link put into the
    # FAM record with this xref (``family`` is then a blank record).
    split_from: str | None = None
    # Evidence of step links left out with no link of the child to the same
    # parent to keep it: cited for the child (xref) in general.
    person_citations: list[tuple[str, list[CitationRec]]] = field(default_factory=list)
    # The merged records' children it already had, where they disagree with it.
    conflicts: list[RelationConflict] = field(default_factory=list)

    def partner(self, slot: int) -> str | None:
        return self.partner1 if slot == 1 else self.partner2
