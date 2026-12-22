"""The plan of an import's families: each family to write and its child links, worked out
from the file alone (``writer.plan_families``)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from app.domain.gedcom import mapping
from app.domain.gedcom.mapping import CitationRec

_SWAPPED = {"HUSB": "WIFE", "WIFE": "HUSB", "_FREL": "_MREL", "_MREL": "_FREL"}


def _relations(child: str, lines: Iterable[dict]) -> set[tuple[str, str, str | None]]:
    """What a child's ``_FREL`` / ``_MREL`` lines say, each as the archive reads it."""

    return {
        (child, line["t"], mapping.PEDIGREE.get(str(line.get("v") or "").strip().upper()))
        for line in lines
        if line["t"] in ("_FREL", "_MREL")
    }


@dataclass
class ChildPlan:
    xref: str
    relation1: str
    relation2: str
    link: mapping.ChildOf | None
    # Evidence of a step link left out because this link already says it.
    extra_citations: list[CitationRec] = field(default_factory=list)

    # Lines kept under the child's links to further FAM records of the same couple.
    extra_lines: list[dict] = field(default_factory=list)

    @property
    def kept(self) -> mapping.Kept | None:
        """The link's kept lines, those of the joined links with them."""

        if self.link is None or not self.extra_lines:
            return self.link
        return mapping.Kept(ext=[*self.link.ext, *self.extra_lines], orig=self.link.orig)

    def relation_to(self, slot: int) -> str:
        return self.relation1 if slot == 1 else self.relation2

    @property
    def citations(self) -> list[CitationRec]:
        return (self.link.citations if self.link is not None else []) + self.extra_citations


@dataclass
class RelationConflict:
    """FAM records of one couple disagree on how a child belongs to one of them:
    ``claims`` in file order, the first record's first (kept unless the import was told
    otherwise). Child and parent by their xrefs."""

    child: str
    parent: str
    claims: list[str]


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

    @property
    def kept(self) -> mapping.Kept:
        """The kept lines of every FAM record written as this family."""

        if not self.merged:
            return self.family
        first = self.family
        orig = {
            **first.orig,
            "merged": [record.xref for record in self.merged],
            "partner_ext": {t: list(x) for t, x in (first.orig.get("partner_ext") or {}).items()},
            "chil_ext": {c: list(x) for c, x in (first.orig.get("chil_ext") or {}).items()},
            "note_ext": mapping.joined_lines(
                *(record.orig.get("note_ext") or () for record in (first, *self.merged))
            ),
        }
        # Which relation lines a child already has: another word for the same is no news.
        said = {
            key for child, lines in orig["chil_ext"].items() for key in _relations(child, lines)
        }
        for record in self.merged:
            # HUSB and WIFE the other way round: each line stays with its partner.
            swap = _SWAPPED if record.partner1 != first.partner1 else {}
            for tag, lines in (record.orig.get("partner_ext") or {}).items():
                orig["partner_ext"].setdefault(swap.get(tag, tag), []).extend(lines)
            for child, lines in (record.orig.get("chil_ext") or {}).items():
                turned = [{**line, "t": swap.get(line["t"], line["t"])} for line in lines]
                kept = orig["chil_ext"].setdefault(child, [])
                for line in turned:
                    keys = _relations(child, [line])
                    if not keys or not keys <= said:
                        said |= keys
                        kept.append(line)
            if "stat" in record.orig:
                orig.setdefault("stat", record.orig["stat"])
        return mapping.Kept(
            ext=[*first.ext, *(line for record in self.merged for line in record.ext)],
            orig={key: value for key, value in orig.items() if value},
        )

    def partner(self, slot: int) -> str | None:
        return self.partner1 if slot == 1 else self.partner2
