"""FAM records, and the partner and child links a file wrote on one side only."""

from __future__ import annotations

from app.domain.gedcom.lines import Node
from app.domain.gedcom.mapping.base import MapperBase
from app.domain.gedcom.mapping.records import (
    MAX_CHILDREN,
    NOTE,
    PEDIGREE,
    ChildOf,
    FamilyRec,
    PersonRec,
    Report,
    raw,
)


class FamilyMapper(MapperBase):
    """Families."""

    def family(self, node: Node) -> FamilyRec:
        family = FamilyRec(xref=node.xref or "")
        where = node.xref or f"line {node.line}"
        seen_children: set[str] = set()
        notes: list[Node] = []
        cites: list[Node] = []
        objes: list[Node] = []
        for child in node.children:
            tag = child.tag
            if tag in ("HUSB", "WIFE") and child.pointer:
                if self.index.get(child.pointer) is None or self.index[child.pointer].tag != "INDI":
                    self.report.warn("broken_pointer", f"{where}: {tag} {child.value}")
                    continue
                slot = "partner1" if tag == "HUSB" else "partner2"
                if getattr(family, slot) is not None:
                    self.keep(family, child, where)
                    continue
                setattr(family, slot, child.pointer)
                if child.children:
                    family.orig.setdefault("partner_ext", {})[tag] = [
                        raw(c) for c in child.children
                    ]
            elif tag == "CHIL" and child.pointer:
                if self.index.get(child.pointer) is None or self.index[child.pointer].tag != "INDI":
                    self.report.warn("broken_pointer", f"{where}: CHIL {child.value}")
                    continue
                if child.pointer in seen_children:
                    continue
                seen_children.add(child.pointer)
                family.children.append(child.pointer)
                if child.children:
                    family.orig.setdefault("chil_ext", {})[child.pointer] = [
                        raw(c) for c in child.children
                    ]
            elif tag in ("NOTE", "SNOTE"):
                notes.append(child)
            elif tag == "SOUR":
                cites.append(child)
            elif tag == "OBJE":
                objes.append(child)
            elif tag == "_STAT" and child.value:
                status = child.value.strip().casefold()
                if any(word in status for word in ("partner", "not married", "never", "unmarried")):
                    family.kind = "partners"
                elif "married" in status:
                    family.kind = "married"
                family.orig["stat"] = child.value
            else:
                event = self.event(child, where, family=True)
                if event is not None:
                    family.events.append(event)
                else:
                    self.keep(family, child, where)
        if family.partner1 is not None and family.partner1 == family.partner2:
            self.report.warn("same_partner_twice", where)
            family.partner2 = None
        if any(event.type == "marriage" for event in family.events):
            family.kind = "married"
        family.note = self.cut(self.notes(notes), NOTE, "family note")
        self.keep_note_lines(family, notes)
        family.citations = self.citations(cites, where)
        family.media = self.media_refs(objes, where)
        return family


def _link_both_ways(people: list[PersonRec], families: list[FamilyRec], report: Report) -> None:
    """A family that lacks a child or partner its INDI names gets them (and
    the other way round), the way most programs read files from tools that
    wrote only one side."""

    by_xref = {family.xref: family for family in families}
    children = {family.xref: set(family.children) for family in families}
    sex = {person.xref: person.sex for person in people}
    by_person = {person.xref: person for person in people}
    # The first link of each person to each family.
    links = {
        (person.xref, link.family_xref): link
        for person in by_person.values()
        for link in reversed(person.child_of)
    }
    # FTM / Legacy write a child's relations to each partner under FAM.CHIL:
    # they count unless the child's own FAMC says otherwise.
    for family in families:
        for child_xref, lines in (family.orig.get("chil_ext") or {}).items():
            relations = {
                line["t"]: PEDIGREE.get(str(line.get("v") or "").strip().upper())
                for line in lines
                if line.get("t") in ("_FREL", "_MREL")
            }
            relations = {tag: value for tag, value in relations.items() if value}
            person = by_person.get(child_xref)
            if not relations or person is None:
                continue
            link = links.get((child_xref, family.xref))
            if link is None:
                link = ChildOf(family_xref=family.xref)
                person.child_of.append(link)
                links[(child_xref, family.xref)] = link
            elif any(key in link.orig for key in ("pedi", "_frel", "_mrel")):
                continue
            link.relation1 = relations.get("_FREL", link.relation1)
            link.relation2 = relations.get("_MREL", link.relation2)
    for person in people:
        for link in person.child_of:
            family = by_xref.get(link.family_xref)
            if family is None:
                report.warn("broken_pointer", f"{person.xref}: FAMC {link.family_xref}")
                continue
            if person.xref not in children[family.xref]:
                children[family.xref].add(person.xref)
                family.children.append(person.xref)
                report.warn("one_sided_link", f"{person.xref} FAMC {family.xref}")
        for xref in person.partner_in:
            family = by_xref.get(xref)
            if family is None:
                continue
            if person.xref in (family.partner1, family.partner2):
                continue
            slot = "partner2" if sex.get(person.xref) == "female" else "partner1"
            other = "partner1" if slot == "partner2" else "partner2"
            if getattr(family, slot) is None:
                setattr(family, slot, person.xref)
            elif getattr(family, other) is None:
                setattr(family, other, person.xref)
            else:
                report.warn("extra_partner", f"{person.xref} FAMS {family.xref}")
                continue
            report.warn("one_sided_link", f"{person.xref} FAMS {family.xref}")
    for family in families:
        if len(family.children) > MAX_CHILDREN:
            report.warn("too_many_children", family.xref)
            family.children = family.children[:MAX_CHILDREN]
