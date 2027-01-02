"""The records: INDI, FAM, SOUR, REPO and the kept records of other kinds."""

from __future__ import annotations

from uuid import UUID

from app.application.archive.places import record_day
from app.application.archive.store import event_date
from app.application.exports.gedcom.base import ExporterBase
from app.application.exports.gedcom.tables import (
    PEDIGREE_V7,
    PEDIGREE_WORDS,
    SEX,
)
from app.application.exports.gedcom.xrefs import _natural
from app.domain import dates
from app.domain.gedcom import check, mapping
from app.domain.gedcom.output import Line
from db.models import (
    Event,
    Family,
    FamilyChild,
    GedcomRecord,
    Person,
    Repository,
    Source,
)


class RecordWriter(ExporterBase):
    """People, families, sources, repositories, other records."""

    # -- records ---------------------------------------------------------------------------------

    def person(self, person: Person) -> Line:
        snap = self.snapshot
        kept = self._kept("person", person.id)
        orig = self.orig(kept)
        indi = Line("INDI", xref=self.xref("person", person.id))
        self.names(indi, person)
        sex = indi.add("SEX", SEX[person.sex])
        if orig.get("sex"):
            for child in orig["sex"].get("c", []) or []:
                sex.children.append(self.raw(child, "LEAF", kept.import_id, sex.children))  # type: ignore[union-attr]
        if person.living_override is not None:
            indi.add("_LIVING", "Y" if person.living_override else "N")
        claims = self.person_claims.get(person.id, [])
        for event in self._ordered(claims, life=True):
            self.event(indi, event, family=False, owner_id=person.id)
        for event, _preferred in claims:
            raw_found = self.orig(self._kept("event", event.id)).get("indi_asso") or {}
            event_kept = self._kept("event", event.id)
            for row in snap.participants.get(event.id, []):
                if row.person_id is None or row.person_id == person.id:
                    continue
                raw = self._asso_raw(
                    raw_found, row.person_id, event_kept.import_id if event_kept else None
                )
                if raw is not None:
                    self._asso(indi, row.person_id, row.role, raw, event_kept.import_id)  # type: ignore[union-attr]
        for link in sorted(
            snap.child_of.get(person.id, []),
            key=lambda row: _natural(self.xref("family", row.family_id)),
        ):
            self._famc(indi, link)
        fams_kept = orig.get("fams") or {}
        for family in sorted(
            snap.partner_in.get(person.id, []),
            key=lambda row: _natural(self.xref("family", row.id)),
        ):
            fams = indi.add("FAMS", self.xref("family", family.id), verbatim=True)
            for pointer, children in fams_kept.items():
                if kept and self.xrefs.imported.get((kept.import_id, pointer)) == fams.value:
                    for child in children:
                        fams.children.append(self.raw(child, "FAMS", kept.import_id, fams.children))
        self.notes(indi, person.biography, kept, *self.merged_rows("person", person.id))
        self.citations(indi, ("person", person.id))
        self.objects(indi, "person", person.id)
        self.keep(indi, kept, "INDI")
        self.keep_merged(indi, "person", person.id, "INDI")
        return indi

    def _famc(self, indi: Line, link: FamilyChild) -> None:
        famc = indi.add("FAMC", self.xref("family", link.family_id), verbatim=True)
        kept = self._kept("child", link.child_id, link.family_id)
        if link.relation1 == link.relation2:
            relation = link.relation1
            phrase = self._pedigree_phrase(relation, kept)
            if relation != "birth" or phrase or self.orig(kept).get("pedi"):
                if self.v7 and relation not in PEDIGREE_V7:
                    phrase = phrase or PEDIGREE_WORDS[relation]
                    famc.add("PEDI", "OTHER").add("PHRASE", phrase)
                elif self.v7:
                    famc.add("PEDI", PEDIGREE_V7[relation]).put("PHRASE", phrase)
                else:
                    famc.add("PEDI", relation).put("_PHRASE", phrase)
        else:
            famc.add("_FREL", PEDIGREE_WORDS[link.relation1])
            famc.add("_MREL", PEDIGREE_WORDS[link.relation2])
        self.citations(
            famc, ("child", link.family_id, link.child_id), "_SOUR" if self.v7 else "SOUR"
        )
        self.keep(famc, kept, "FAMC")
        if kept and kept.data:
            for scope, lines in kept.data.get("merged_ext", {}).items():
                self.keep(famc, {"import_id": UUID(scope), "data": {"ext": lines}}, "FAMC")

    def _pedigree_phrase(self, relation: str, kept: GedcomRecord | None) -> str | None:
        """The file's own words for the relation, while it is still the one they said."""

        orig = self.orig(kept)
        phrase = orig.get("pedi_phrase")
        if not phrase:
            return None
        written = str(orig.get("pedi") or "BIRTH").strip().upper()
        if written == "OTHER":
            said = mapping.PEDIGREE.get(phrase.upper(), "unknown")
        else:
            said = mapping.PEDIGREE.get(written)
        return phrase if said == relation else None

    def family(self, family: Family) -> Line:
        snap = self.snapshot
        kept = self._kept("family", family.id)
        orig = self.orig(kept)
        line = Line("FAM", xref=self.xref("family", family.id))
        import_id = kept.import_id if kept else None
        for tag, partner in (("HUSB", family.partner1_id), ("WIFE", family.partner2_id)):
            if partner is None:
                continue
            slot = line.add(tag, self.xref("person", partner), verbatim=True)
            for child in (orig.get("partner_ext") or {}).get(tag, []):
                slot.children.append(self.raw(child, "PHRASED", import_id, slot.children))
        chil_ext = orig.get("chil_ext") or {}
        for row in snap.children.get(family.id, []):
            chil = line.add("CHIL", self.xref("person", row.child_id), verbatim=True)
            for pointer, children in chil_ext.items():
                if import_id and self.xrefs.imported.get((import_id, pointer)) == chil.value:
                    for child in children:
                        if not _relation_line_holds(child, row):
                            continue
                        chil.children.append(self.raw(child, "PHRASED", import_id, chil.children))
        events = self._ordered(self.family_claims.get(family.id, []), life=False)
        for event in events:
            self.event(line, event, family=True, owner_id=family.id)
        status = self._status(family, orig, events)
        if status:
            line.add("_STAT", status)
        self.notes(line, family.note, kept, *self.merged_rows("family", family.id))
        self.citations(line, ("family", family.id))
        self.objects(line, "family", family.id)
        self.keep(line, kept, "FAM")
        self.keep_merged(line, "family", family.id, "FAM")
        return line

    @staticmethod
    def _status(family: Family, orig: dict, events: list[Event]) -> str | None:
        written = orig.get("stat")
        married = any(event.type == "marriage" for event in events)
        if written:
            word = written.casefold()
            partners = any(
                text in word for text in ("partner", "not married", "never", "unmarried")
            )
            reads = (
                "partners"
                if partners
                else ("married" if "married" in word or married else "unknown")
            )
            if reads == family.kind:
                return written
        if family.kind == "partners":
            return "NOT MARRIED"
        if family.kind == "married" and not married:
            return "MARRIED"
        return None

    def source(self, source: Source) -> Line:
        kept = self._kept("source", source.id)
        orig = self.orig(kept)
        import_id = kept.import_id if kept else None
        line = Line("SOUR", xref=self.xref("source", source.id))
        line.add("ABBR" if orig.get("abbr_title") else "TITL", source.title)
        line.put("AUTH", source.author)
        if source.repository_id is not None:
            repo = line.add("REPO", self.xref("repository", source.repository_id), verbatim=True)
            if source.call_number:
                caln = repo.add("CALN", source.call_number)
                for child in (orig.get("caln") or {}).get("c", []) or []:
                    caln.children.append(self.raw(child, "CALN", import_id, caln.children))
            for child in orig.get("repo_ext", []) or []:
                repo.children.append(self.raw(child, "REPO_CITATION", import_id, repo.children))
        value = _source_date(source)
        day = record_day(source)
        period = value is not None and value.qualifier in ("from", "to", "from_to")
        top_date = value is not None and (
            orig.get("date_tag") and not self.v7 or self.v7 and not period
        )
        if top_date:
            self.date(line, value, "_DATE" if self.v7 else "DATE")
        if (value is not None and not top_date) or source.place_id or source.place_text:
            even_kept = orig.get("data_even") or {}
            data = line.add("DATA")
            even = data.add("EVEN", even_kept.get("v") or "EVEN")
            if not top_date:
                self.date(even, value)
            self.place(even, source.place_id, source.place_text, day)
            for child in even_kept.get("c", []) or []:
                if child.get("t") not in ("DATE", "PLAC"):
                    even.children.append(self.raw(child, "SOUR_EVEN", import_id, even.children))
        if source.url:
            tag = orig.get("url_tag") or "_URL"
            if self.v7 and not check.allowed("SOUR", tag):
                tag = "_URL"
            line.add(tag, source.url)
        kind_tag = orig.get("kind_tag")
        if source.kind != "other" or kind_tag:
            tag, word = kind_tag or ["_TYPE", source.kind]
            reads = mapping.SOURCE_KINDS_BY_MEDIUM.get(str(word).upper()) or (
                str(word).lower() if str(word).lower() in mapping.SOURCE_KINDS else None
            )
            if reads != source.kind:
                tag, word = "_TYPE", source.kind
            if self.v7 and not check.allowed("SOUR", tag):
                tag = "_" + tag.lstrip("_")
            if source.kind != "other" or reads == "other":
                line.add(tag, word)
        self.notes(line, source.note, kept)
        self.objects(line, "source", source.id)
        self.keep(line, kept, "SOUR")
        return line

    def repository(self, repo: Repository) -> Line:
        kept = self._kept("repository", repo.id)
        orig = self.orig(kept)
        line = Line("REPO", xref=self.xref("repository", repo.id))
        line.add("NAME", repo.name)
        if repo.address:
            addr = line.add("ADDR", repo.address)
            for child in (orig.get("addr") or {}).get("c", []) or []:
                addr.children.append(self.raw(child, "ADDR", kept.import_id, addr.children))  # type: ignore[union-attr]
        if repo.url:
            tag = orig.get("url_tag") or "WWW"
            if self.v7 and not check.allowed("REPO", tag):
                tag = "WWW"
            line.add(tag, repo.url)
        line.put("_ABBR", repo.short_name)
        self.notes(line, repo.note, kept)
        self.keep(line, kept, "REPO")
        return line

    def other(self, row: GedcomRecord) -> Line | None:
        raw = (row.data or {}).get("raw")
        if not raw:
            return None
        line = self.raw({**raw, "x": None}, "FILE_ROOT" if self.v7 else None, row.import_id, [])
        line.xref = self.xref("record", row.id)
        return line


def _relation_line_holds(item: dict, link: FamilyChild) -> bool:
    """Whether a kept line under FAM.CHIL may be written back: a ``_FREL`` / ``_MREL``
    only while it still says the child's relation to that partner. ``Step`` never does
    (a step-parent is a partnership, not a link), nor a relation the import or a
    migration changed since."""

    tag = item.get("t")
    if tag not in ("_FREL", "_MREL"):
        return True
    relation = mapping.PEDIGREE.get(str(item.get("v") or "").strip().upper())
    if relation is None:
        return True  # a word the archive never read: kept as written
    return relation == (link.relation1 if tag == "_FREL" else link.relation2)


def _source_date(source: Source) -> dates.GenealogicalDate | None:
    return event_date(source)  # type: ignore[arg-type]
