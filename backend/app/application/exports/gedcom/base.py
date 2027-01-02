"""What every part of the export shares: pointers, kept lines and small values (dates,
places, notes, citations, media links)."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date
from uuid import UUID

from app.application.exports.gedcom.tables import (
    _CALENDAR_ESCAPE,
    _DATE_PAYLOAD,
    _V7_TAG,
    NO_PART,
    PLACE_FORM_WORDS,
    QUALITY,
)
from app.application.exports.gedcom.xrefs import Xrefs
from app.application.imports.places import place_type
from app.domain import dates
from app.domain.gedcom import check
from app.domain.gedcom.lines import POINTER
from app.domain.gedcom.output import Line, clean
from db.models import (
    Event,
    GedcomRecord,
)


def _date_551(value: dates.GenealogicalDate) -> tuple[str, str | None]:
    """The 5.5.1 DATE payload, and the whole phrase when it had to be cut.

    The payload is written as it is (its ``@#DJULIAN@`` must stay single),
    so the user's phrase inside it is made safe here: without control
    characters, on one line (a line break would start a line of its own),
    every other ``@`` doubled, and short enough for a 255-character line."""

    phrase = value.phrase
    if phrase:
        phrase = " ".join(clean(phrase).split()) or "?"
    payload = _date_payload(value, phrase)
    if len(payload) <= _DATE_PAYLOAD or not phrase:
        return payload, None
    # The longest start of the phrase that fits, then "…".
    low, high = 0, len(phrase)
    while low < high:
        middle = (low + high + 1) // 2
        if len(_date_payload(value, phrase[:middle].rstrip() + "…")) <= _DATE_PAYLOAD:
            low = middle
        else:
            high = middle - 1
    return _date_payload(value, phrase[:low].rstrip() + "…"), phrase


def _date_payload(value: dates.GenealogicalDate, phrase: str | None) -> str:
    written = replace(value, phrase=phrase) if phrase != value.phrase else value
    parts = _CALENDAR_ESCAPE.split(dates.gedcom(written))
    return "".join(
        part if _CALENDAR_ESCAPE.fullmatch(part) else part.replace("@", "@@") for part in parts
    )


def _parses(value) -> bool:
    if not value:
        return True
    try:
        dates.parse(str(value))
    except dates.DateError, ValueError:
        return False
    return True


def _coordinate(value: float, positive: str, negative: str) -> str:
    text = f"{abs(value):.6f}".rstrip("0").rstrip(".")
    return f"{positive if value >= 0 else negative}{text}"


@dataclass
class _Target:
    """A media link to write under a record: stored media or a missing file."""

    xref: str
    crop: tuple[int, int, int, int] | None = None
    primary: bool = False
    portrait: tuple[float, float, float, float] | None = None
    title: str | None = None
    prim_tag: str = "_PRIM"
    kept: GedcomRecord | dict | None = None
    # The kept lines of links merged into this one (``people.merge``).
    merged: tuple[GedcomRecord, ...] = ()


class ExporterBase:
    def __post_init__(self) -> None:
        self.v7 = self.version == "7.0"
        self.xrefs = Xrefs(self.v7)
        self._assign()
        self._missing_targets()
        self._claims()

    def _claims(self) -> None:
        """Each event under its first principal: a person's or a family's."""

        self.person_claims: dict[UUID, list[tuple[Event, bool]]] = defaultdict(list)
        self.family_claims: dict[UUID, list[tuple[Event, bool]]] = defaultdict(list)
        for event in self.snapshot.events.values():
            rows = self.snapshot.participants.get(event.id, [])
            person = next((r for r in rows if r.role == "principal" and r.person_id), None)
            family = next((r for r in rows if r.role == "principal" and r.family_id), None)
            if person is not None:
                self.person_claims[person.person_id].append((event, person.preferred))
            elif family is not None:
                self.family_claims[family.family_id].append((event, family.preferred))

    # -- pointers ------------------------------------------------------------

    def _kept(self, kind: str, record_id: UUID, part: UUID = NO_PART) -> GedcomRecord | None:
        return self.snapshot.kept.get((kind, record_id, part))

    def _wanted(self, kind: str, record_id: UUID) -> GedcomRecord | None:
        return self._kept(kind, record_id)

    def _assign(self) -> None:
        snap = self.snapshot
        plan: list[tuple[tuple[str, UUID], str, GedcomRecord | None, str | None]] = []
        for person in snap.people:
            row = self._wanted("person", person.id)
            plan.append((("person", person.id), "I", row, row.xref if row else None))
        for family in snap.families:
            row = self._wanted("family", family.id)
            plan.append((("family", family.id), "F", row, row.xref if row else None))
        for source in snap.sources:
            row = self._wanted("source", source.id)
            plan.append((("source", source.id), "S", row, row.xref if row else None))
        for repo in snap.repositories:
            row = self._wanted("repository", repo.id)
            plan.append((("repository", repo.id), "R", row, row.xref if row else None))
        for item in snap.media:
            row = self._wanted("media", item.id)
            plan.append((("media", item.id), "O", row, row.xref if row else None))
        for item in snap.missing:
            wanted = (item.data or {}).get("xref")
            plan.append((("missing", item.id), "O", None, wanted))
        for row in snap.records:
            tag = ((row.data or {}).get("raw") or {}).get("t", "")
            prefix = "U" if tag == "SUBM" else "X"
            plan.append((("record", row.id), prefix, row, row.xref))
        for key, _prefix, _row, wanted in plan:
            self.xrefs.claim(key, wanted)
        for key, prefix, _row, _wanted in plan:
            self.xrefs.fresh(key, prefix)
        # Pointers inside kept lines name records of their own import.
        missing_imports = {item.id: item.import_id for item in snap.missing}
        for key, _prefix, row, wanted in plan:
            import_id = row.import_id if row is not None else missing_imports.get(key[1])
            if import_id is not None and wanted:
                self.xrefs.imported.setdefault((import_id, wanted), self.xrefs.of[key])
            if key[0] == "family" and row is not None:
                for merged in ((row.data or {}).get("orig") or {}).get("merged", []):
                    self.xrefs.imported.setdefault((row.import_id, merged), self.xrefs.of[key])
        # A person or family merged into another: its pointers reach the one that stays.
        for (kind, record_id), rows in snap.merged_kept.items():
            # Rows of a survivor deleted since (``gedcom_records`` has no foreign key).
            survivor = self.xrefs.of.get((kind, record_id))
            if kind not in ("person", "family") or survivor is None:
                continue
            for row in rows:
                aliases = [row.xref] if row.xref else []
                if kind == "family":
                    aliases += ((row.data or {}).get("orig") or {}).get("merged", [])
                for alias in aliases:
                    self.xrefs.imported.setdefault((row.import_id, alias), survivor)

    def xref(self, kind: str, record_id: UUID) -> str:
        return self.xrefs.of[(kind, record_id)]

    def _missing_targets(self) -> None:
        """Missing files, by the record that shows them."""

        self.missing_by: dict[tuple, list[_Target]] = defaultdict(list)
        for item in self.snapshot.missing:
            xref = self.xref("missing", item.id)
            for link in item.links or []:
                target = link.get("target")
                try:
                    target_id = UUID(str(link.get("id")))
                except ValueError:
                    continue
                crop = link.get("crop")
                self.missing_by[(target, target_id)].append(
                    _Target(
                        xref=xref,
                        crop=tuple(round(value) for value in crop) if crop else None,  # type: ignore[arg-type]
                        primary=bool(link.get("primary")),
                        portrait=link.get("portrait"),
                        prim_tag=((link.get("data") or {}).get("orig") or {}).get("prim")
                        or "_PRIM",
                        kept={"data": link.get("data"), "import_id": item.import_id},
                    )
                )

    # -- kept lines -------------------------------------------------------------

    def _pointer(self, value: str, import_id: UUID | None) -> str | None:
        if import_id is not None:
            found = self.xrefs.imported.get((import_id, value))
            if found is not None:
                return found
        return None

    def raw(self, item: dict, structure: str | None, import_id: UUID | None, siblings: list[Line]):
        """A kept line (and what was under it) as it stood in its file."""

        tag = str(item.get("t", "_X"))
        value = item.get("v")
        verbatim = False
        if isinstance(value, str) and POINTER.match(value):
            value = self._pointer(value, import_id) or "@VOID@"
            verbatim = True
        next_structure = None
        if self.v7:
            tag = tag.upper()
            if not _V7_TAG.match(tag):
                tag = "_" + re.sub(r"[^A-Z0-9_]", "", tag)
            if structure is not None and not tag.startswith("_"):
                if self._fits(structure, tag, value, siblings):
                    next_structure = check.child_structure(structure, tag)
                else:
                    tag = "_" + tag
        line = Line(tag, value, verbatim=verbatim)
        for child in item.get("c", []) or []:
            line.children.append(self.raw(child, next_structure, import_id, line.children))
        if item.get("x") and structure is None:
            line.xref = item["x"]
        return line

    def _fits(self, structure: str, tag: str, value, siblings: list[Line]) -> bool:
        rule = check.STRUCTURES.get(structure, {}).get(tag)
        if rule is None:
            return False
        if sum(1 for line in siblings if line.tag == tag) >= rule[1]:
            return False
        enum = check.ENUMS.get((structure, tag))
        if enum is not None and str(value or "").strip() not in enum:
            return False
        return not (tag in ("DATE", "SDATE") and not _parses(value))

    def keep(self, line: Line, row: GedcomRecord | dict | None, structure: str) -> None:
        """Write the kept lines of ``row`` under ``line``."""

        if row is None:
            return
        if isinstance(row, dict):
            data, import_id = row.get("data") or {}, row.get("import_id")
        else:
            data, import_id = row.data or {}, row.import_id
        for item in data.get("ext", []) or []:
            line.children.append(self.raw(item, structure, import_id, line.children))

    def keep_merged(self, line: Line, kind: str, record_id: UUID, structure: str) -> None:
        """Write the kept lines of the records merged into this one under ``line``."""

        for row in self.snapshot.merged_kept.get((kind, record_id), []):
            self.keep(line, row, structure)

    @staticmethod
    def orig(row: GedcomRecord | None) -> dict:
        return ((row.data or {}).get("orig") or {}) if row is not None else {}

    # -- small values ----------------------------------------------------------------

    def date(
        self, line: Line, value: dates.GenealogicalDate | None, tag: str = "DATE"
    ) -> Line | None:
        if value is None:
            return None
        if self.v7:
            text, phrase = dates.gedcom7(value)
            found = line.add(tag, text, verbatim=True)
            if phrase:
                found.add("PHRASE", phrase)
            return found
        payload, whole = _date_551(value)
        found = line.add(tag, payload, verbatim=True)
        # 5.5.1 has no PHRASE under DATE: the words travel as ``_PHRASE``.
        if value.phrase and value.start is not None and value.qualifier != "exact":
            found.add("_PHRASE", value.phrase)
        elif whole:
            # Too long for the DATE line: all of it here (the import prefers it).
            found.add("_PHRASE", whole)
        return found

    def place(self, line: Line, place_id: UUID | None, text: str | None, day: date | None,
              kept: dict | None = None, tag: str = "PLAC",
              import_id: UUID | None = None) -> None:  # fmt: skip
        """The place; ``kept`` its file's other lines, with ``import_id`` the import they came
        from (so a pointer among them names the record it pointed to)."""

        index = self.snapshot.places
        if place_id is not None and place_id in index:
            chain = index.places.chain(place_id, day or index.today)
            plac = line.add(tag, ", ".join(index.name(pid, day) for pid in chain))
            types = [index.rows[pid].type for pid in chain]
            guessed = [place_type(None, number, len(chain)) for number in range(len(chain))]
            if types != guessed:
                # Only types the import would not guess from the position.
                plac.add("FORM", ", ".join(PLACE_FORM_WORDS.get(kind, "Place") for kind in types))
            place = index.rows[place_id]
            if place.latitude is not None and place.longitude is not None:
                map_line = plac.add("MAP")
                map_line.add("LATI", _coordinate(place.latitude, "N", "S"))
                map_line.add("LONG", _coordinate(place.longitude, "E", "W"))
        elif text:
            plac = line.add(tag, text)
        else:
            return
        if kept:
            for child in kept.get("c", []) or []:
                if child.get("t") not in ("FORM", "MAP"):
                    plac.children.append(self.raw(child, "PLAC", import_id, plac.children))

    def notes(self, line: Line, text: str | None, *rows: GedcomRecord | dict | None) -> None:
        """The note, and under it what the file had under the notes it was read from
        (``rows``: the record's own kept lines and those of records merged into it)."""

        if not text:
            return
        note = line.add("NOTE", text)
        for row in rows:
            if row is None:
                continue
            if isinstance(row, dict):
                data, import_id = row.get("data") or {}, row.get("import_id")
            else:
                data, import_id = row.data or {}, row.import_id
            for item in (data.get("orig") or {}).get("note_ext", []):
                note.children.append(self.raw(item, "NOTE", import_id, note.children))

    def merged_rows(self, kind: str, record_id: UUID) -> list[GedcomRecord]:
        return self.snapshot.merged_kept.get((kind, record_id), [])

    def citations(self, line: Line, key: tuple, tag: str = "SOUR") -> None:
        for cite in self.snapshot.citations.get(key, []):
            sour = line.add(tag, self.xref("source", cite.source_id), verbatim=True)
            sour.put("PAGE", cite.page)
            kept = self._kept("citation", cite.id)
            rows = [kept] if kept is not None else []
            rows += self.snapshot.merged_kept.get(("citation", cite.id), [])
            data_kept = [
                (item, row.import_id)
                for row in rows
                for item in (row.data or {}).get("ext") or []
                if item.get("t") == "DATA"
            ]
            if cite.excerpt or data_kept:
                data = sour.add("DATA")
                if cite.excerpt:
                    data.add("TEXT", cite.excerpt)
                for item, import_id in data_kept:
                    for child in item.get("c", []) or []:
                        data.children.append(
                            self.raw(child, "CITATION_DATA", import_id, data.children)
                        )
            if cite.quality:
                sour.add("QUAY", QUALITY[cite.quality])
            self.notes(sour, cite.note, *rows)
            for row in rows:
                rest = {**(row.data or {})}
                rest["ext"] = [item for item in rest.get("ext", []) if item.get("t") != "DATA"]
                self.keep(sour, {"data": rest, "import_id": row.import_id}, "CITATION")

    def objects(self, line: Line, kind: str, target_id: UUID) -> None:
        found: list[_Target] = []
        for link in self.snapshot.links.get((kind, target_id), []):
            media = self.media_by_id.get(link.media_id)
            if media is None:
                continue
            kept = self._kept("media_link", link.id)
            orig = self.orig(kept)
            crop = None
            if kind == "person" and link.region_w and media.width and media.height:
                crop = (
                    round((link.region_y or 0) * media.height),
                    round((link.region_x or 0) * media.width),
                    round((link.region_h or 0) * media.height),
                    round(link.region_w * media.width),
                )
            found.append(
                _Target(
                    xref=self.xref("media", media.id),
                    crop=crop,
                    primary=link.id in self.snapshot.portrait_links,
                    portrait=self.snapshot.portrait_links.get(link.id),
                    title=orig.get("titl"),
                    prim_tag=orig.get("prim") or "_PRIM",
                    kept=kept,
                    merged=tuple(self.snapshot.merged_kept.get(("media_link", link.id), [])),
                )
            )
        found += self.missing_by.get((kind, target_id), [])
        # The app's portrait comes first; a missing file marked primary is not a second one.
        primary = next((target for target in found if target.primary), None)
        for target in found:
            obje = line.add("OBJE", target.xref, verbatim=True)
            if target.crop is not None:
                crop = obje.add("CROP" if self.v7 else "_CROP")
                for part, number in zip(
                    ("TOP", "LEFT", "HEIGHT", "WIDTH"), target.crop, strict=True
                ):
                    crop.add(part, str(max(0, int(number))))
            obje.put("TITL", target.title)
            if target is primary:
                obje.add(target.prim_tag, "Y")
                if target.portrait is not None:
                    obje.add("_FAM_CROP", " ".join(map(str, target.portrait)))
            if isinstance(target.kept, dict):
                data = target.kept.get("data") or {}
                if data.get("orig", {}).get("titl") and target.title is None:
                    obje.add("TITL", data["orig"]["titl"])
                self.keep(obje, target.kept, "OBJE_LINK")
            else:
                self.keep(obje, target.kept, "OBJE_LINK")
            for row in target.merged:
                self.keep(obje, row, "OBJE_LINK")
