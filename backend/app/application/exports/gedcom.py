"""The whole archive as GEDCOM 7.0 or 5.5.1, or as GEDZIP with its files.

Every person, family, source, repository and media item becomes a record,
with what the archive knows about it and every line an import kept on it
(``gedcom_records``) written back where it came from. Pointers are stable
per archive: a record keeps the xref it was imported with when that is free
and valid for the version, and the rest are numbered after them in the
order they were made, so exporting the same archive twice gives the same
file. Places are written as the jurisdiction they had on the event's date.

The 7.0 file keeps to the 7.0 structure rules (``check``): a kept line whose
standard tag 7.0 does not allow where it stands (``RIN``, a 5.5.1 ``QUAY``
value the archive could not read) is written as an extension tag
(``_RIN``); the 5.5.1 file writes kept lines as they were. Facts GEDCOM has
no structure for travel as extension tags the import reads back:
``_LIVING``, ``_PRIM``, ``_CROP`` and ``_PHRASE`` (5.5.1), ``_STAT``, ``_TYPE`` (source
kind), ``_ABBR`` (repository short name), ``_KIND`` / ``_DATE`` / ``_PLAC``
(media), ``_SOUR`` (a citation of a child link in 7.0), ``_MILT``, ``_SEPR``.
The 7.0 file documents each extension tag it writes itself in ``HEAD.SCHMA``
(``EXTENSION_TAGS``, described in ``docs/gedcom-extensions.md``); a kept line's
tag from another program stays undocumented, as it came.
"""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from urllib.parse import quote
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import clock
from app.application.archive.places import PlaceIndex, load_places, record_day
from app.application.archive.store import event_date
from app.application.imports.places import place_type
from app.application.media import decode
from app.domain import dates
from app.domain import event_order as event_rules
from app.domain.gedcom import check, mapping
from app.domain.gedcom.lines import POINTER
from app.domain.gedcom.output import Line, clean, lines
from db.models import (
    Citation,
    Event,
    EventParticipant,
    Family,
    FamilyChild,
    GedcomRecord,
    Media,
    MediaLink,
    MissingMedia,
    Person,
    PersonName,
    Portrait,
    Repository,
    Source,
)

VERSIONS = ("7.0", "5.5.1")
PRODUCT = "FAMILYINATOR3000"
PRODUCT_NAME = "Familyinator3000"
PRODUCT_VERSION = "0.1.0"
EXTENSION_URI = (
    "https://gitea.misaka.ai/inator3000/familyinator3000/src/branch/main/docs/gedcom-extensions.md#"
)
# The extension tags the 7.0 writer itself uses (``docs/gedcom-extensions.md``).
EXTENSION_TAGS = (
    "_ABBR", "_DATE", "_FREL", "_KIND", "_LIVING", "_MILT", "_MREL", "_PATR", "_PLAC",
    "_PRIM", "_SEPR", "_SOUR", "_STAT", "_TYPE", "_URL", "_VALUE",
)  # fmt: skip

SEX = {"male": "M", "female": "F", "other": "X", "unknown": "U"}
QUALITY = {"primary": "3", "secondary": "2", "questionable": "1", "unreliable": "0"}
INDIVIDUAL_TAGS = {
    "birth": "BIRT",
    "baptism": "BAPM",
    "death": "DEAT",
    "burial": "BURI",
    "cremation": "CREM",
    "residence": "RESI",
    "occupation": "OCCU",
    "education": "EDUC",
    "emigration": "EMIG",
    "immigration": "IMMI",
    "census": "CENS",
    "military_service": "_MILT",
}
FAMILY_TAGS = {
    "marriage": "MARR",
    "divorce": "DIV",
    "engagement": "ENGA",
    "annulment": "ANUL",
    "separation": "_SEPR",
}
# Types written as ``EVEN`` + ``TYPE`` (the import reads them back).
EVEN_WORDS = {"move": "Move"}
ROLE_V7 = {"godparent": "GODP", "witness": "WITN", "officiant": "OFFICIATOR"}
ROLE_WORDS = {
    "godparent": "Godparent",
    "witness": "Witness",
    "officiant": "Officiant",
    "informant": "Informant",
    "principal": "Principal",
    "other": "Other",
}
PEDIGREE_V7 = {"birth": "BIRTH", "adopted": "ADOPTED", "foster": "FOSTER"}
PEDIGREE_WORDS = {
    "birth": "Birth",
    "adopted": "Adopted",
    "foster": "Foster",
    "unknown": "Unknown",
}
NAME_TYPE_V7 = {"married": "MARRIED", "also_known_as": "AKA"}
NAME_TYPE_551 = {"married": "married", "also_known_as": "aka", "religious": "religious"}
PLACE_FORM_WORDS = {
    "country": "Country",
    "region": "Region",
    "district": "District",
    "settlement": "City",
    "parish": "Parish",
    "building": "Building",
    "cemetery": "Cemetery",
    "other": "Place",
}
FORM_WORDS = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/webp": "webp",
    "image/tiff": "tif",
    "image/heic": "heic",
    "image/avif": "avif",
    "application/pdf": "pdf",
    "text/plain": "txt",
}
FORM_TYPES = {word: media_type for media_type, word in FORM_WORDS.items()} | {
    "jpeg": "image/jpeg",
    "tiff": "image/tiff",
    "text": "text/plain",
}
_V7_XREF = re.compile(r"^@[A-Z0-9_]{1,20}@$")
_V551_XREF = re.compile(r"^@[A-Za-z0-9_]{1,20}@$")
_V7_TAG = re.compile(r"^_?[A-Z0-9_]+$")
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:(?!\\)")
_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
NO_PART = UUID(int=0)
_CALENDAR_ESCAPE = re.compile(r"(@#D[A-Z ]+@)")
# A DATE line is ``n DATE <payload>``: the payload leaves room for the level.
_DATE_PAYLOAD = 240
_URL_SAFE = "/%?#[]@!$&'()*+,;=:~"


# -- what is exported ----------------------------------------------------------------


@dataclass
class Snapshot:
    """Every row of one archive the export writes."""

    workspace_id: UUID
    people: list[Person]
    names: dict[UUID, list[PersonName]]
    families: list[Family]
    children: dict[UUID, list[FamilyChild]]
    child_of: dict[UUID, list[FamilyChild]]
    partner_in: dict[UUID, list[Family]]
    events: dict[UUID, Event]
    participants: dict[UUID, list[EventParticipant]]
    sources: list[Source]
    repositories: list[Repository]
    citations: dict[tuple, list[Citation]]
    media: list[Media]
    links: dict[tuple, list[MediaLink]]
    portrait_links: set[UUID]
    missing: list[MissingMedia]
    kept: dict[tuple[str, UUID, UUID], GedcomRecord]
    records: list[GedcomRecord]
    places: PlaceIndex
    # The kept lines of people and families merged into another (``part_id`` = the gone id).
    merged_kept: dict[tuple[str, UUID], list[GedcomRecord]] = field(default_factory=dict)


async def _all(db: AsyncSession, model, workspace_id: UUID, *order) -> list:
    statement = select(model).where(model.workspace_id == workspace_id)
    return list((await db.execute(statement.order_by(*order))).scalars())


async def load(db: AsyncSession, workspace_id: UUID) -> Snapshot:
    people = await _all(db, Person, workspace_id, Person.id)
    names: dict[UUID, list[PersonName]] = defaultdict(list)
    for row in await _all(db, PersonName, workspace_id, PersonName.position, PersonName.id):
        names[row.person_id].append(row)
    families = await _all(db, Family, workspace_id, Family.id)
    partner_in: dict[UUID, list[Family]] = defaultdict(list)
    for family in families:
        for partner in (family.partner1_id, family.partner2_id):
            if partner is not None:
                partner_in[partner].append(family)
    children: dict[UUID, list[FamilyChild]] = defaultdict(list)
    child_of: dict[UUID, list[FamilyChild]] = defaultdict(list)
    for row in await _all(db, FamilyChild, workspace_id, FamilyChild.position):
        children[row.family_id].append(row)
        child_of[row.child_id].append(row)
    events = {row.id: row for row in await _all(db, Event, workspace_id, Event.id)}
    participants: dict[UUID, list[EventParticipant]] = defaultdict(list)
    for row in await _all(
        db, EventParticipant, workspace_id, EventParticipant.position, EventParticipant.id
    ):
        participants[row.event_id].append(row)
    citations: dict[tuple, list[Citation]] = defaultdict(list)
    for row in await _all(db, Citation, workspace_id, Citation.id):
        citations[_cited(row)].append(row)
    links: dict[tuple, list[MediaLink]] = defaultdict(list)
    for row in await _all(db, MediaLink, workspace_id, MediaLink.position, MediaLink.id):
        links[_linked(row)].append(row)
    portrait_links = {row.link_id for row in await _all(db, Portrait, workspace_id, Portrait.id)}
    kept: dict[tuple[str, UUID, UUID], GedcomRecord] = {}
    merged_kept: dict[tuple[str, UUID], list[GedcomRecord]] = {}
    records = []
    for row in await _all(db, GedcomRecord, workspace_id, GedcomRecord.id):
        if row.kind == "record":
            records.append(row)
        else:
            kept.setdefault((row.kind, row.record_id, row.part_id), row)
            if row.kind in ("person", "family") and row.part_id != NO_PART:
                merged_kept.setdefault((row.kind, row.record_id), []).append(row)
    snapshot = Snapshot(
        workspace_id=workspace_id,
        people=people,
        names=names,
        families=families,
        children=children,
        child_of=child_of,
        partner_in=partner_in,
        events=events,
        participants=participants,
        sources=await _all(db, Source, workspace_id, Source.id),
        repositories=await _all(db, Repository, workspace_id, Repository.id),
        citations=citations,
        media=await _all(db, Media, workspace_id, Media.id),
        links=links,
        portrait_links=portrait_links,
        missing=await _all(db, MissingMedia, workspace_id, MissingMedia.id),
        kept=kept,
        records=records,
        merged_kept=merged_kept,
        places=await load_places(db, workspace_id, clock.today()),
    )
    # Plain objects from here on: the response streams after the session ends.
    db.expunge_all()
    await db.rollback()
    return snapshot


def _cited(row: Citation) -> tuple:
    if row.child_id is not None:
        return ("child", row.family_id, row.child_id)
    if row.family_id is not None:
        return ("family", row.family_id)
    if row.event_id is not None:
        return ("event", row.event_id)
    if row.person_name_id is not None:
        return ("name", row.person_name_id)
    return ("person", row.person_id)


def _linked(row: MediaLink) -> tuple:
    for kind in ("person", "event", "source", "family"):
        target = getattr(row, f"{kind}_id")
        if target is not None:
            return (kind, target)
    return ("none", None)


# -- xrefs ---------------------------------------------------------------------------------


def _natural(xref: str) -> tuple:
    letters = xref.strip("@").rstrip("0123456789")
    digits = xref.strip("@")[len(letters) :]
    return (letters, int(digits) if digits else -1, xref)


class Xrefs:
    """The export's pointers: imported ones where free and valid, then new."""

    def __init__(self, v7: bool) -> None:
        self.valid = _V7_XREF if v7 else _V551_XREF
        self.used: set[str] = {"@VOID@"}
        self.of: dict[tuple[str, UUID], str] = {}
        # (import, the xref in that file) -> the export's xref.
        self.imported: dict[tuple[UUID, str], str] = {}
        self._counters: dict[str, int] = defaultdict(int)

    def claim(self, key: tuple[str, UUID], wanted: str | None) -> None:
        if wanted and self.valid.match(wanted) and wanted not in self.used:
            self.used.add(wanted)
            self.of[key] = wanted

    def fresh(self, key: tuple[str, UUID], prefix: str) -> None:
        if key in self.of:
            return
        while True:
            self._counters[prefix] += 1
            candidate = f"@{prefix}{self._counters[prefix]}@"
            if candidate not in self.used:
                break
        self.used.add(candidate)
        self.of[key] = candidate


# -- the export ------------------------------------------------------------------------------


@dataclass
class _Target:
    """A media link to write under a record: stored media or a missing file."""

    xref: str
    crop: tuple[int, int, int, int] | None = None
    primary: bool = False
    title: str | None = None
    prim_tag: str = "_PRIM"
    kept: GedcomRecord | dict | None = None


@dataclass
class Exporter:
    snapshot: Snapshot
    version: str
    # GEDZIP: each stored file's path inside the archive.
    with_media: bool = False
    now: datetime = field(default_factory=lambda: datetime.now(UTC))
    media_paths: dict[UUID, str] = field(default_factory=dict)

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
              kept: dict | None = None, tag: str = "PLAC") -> None:  # fmt: skip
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
                    plac.children.append(self.raw(child, "PLAC", None, plac.children))

    def notes(self, line: Line, text: str | None) -> None:
        if text:
            line.add("NOTE", text)

    def citations(self, line: Line, key: tuple, tag: str = "SOUR") -> None:
        for cite in self.snapshot.citations.get(key, []):
            sour = line.add(tag, self.xref("source", cite.source_id), verbatim=True)
            sour.put("PAGE", cite.page)
            kept = self._kept("citation", cite.id)
            kept_lines = ((kept.data or {}).get("ext") or []) if kept is not None else []
            data_kept = next((item for item in kept_lines if item.get("t") == "DATA"), None)
            if cite.excerpt or data_kept:
                data = sour.add("DATA")
                if cite.excerpt:
                    data.add("TEXT", cite.excerpt)
                if data_kept:
                    for child in data_kept.get("c", []) or []:
                        data.children.append(
                            self.raw(child, "CITATION_DATA", kept.import_id, data.children)  # type: ignore[union-attr]
                        )
            if cite.quality:
                sour.add("QUAY", QUALITY[cite.quality])
            self.notes(sour, cite.note)
            if kept is not None:
                rest = {**(kept.data or {})}
                rest["ext"] = [item for item in rest.get("ext", []) if item.get("t") != "DATA"]
                self.keep(sour, {"data": rest, "import_id": kept.import_id}, "CITATION")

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
                    title=orig.get("titl"),
                    prim_tag=orig.get("prim") or "_PRIM",
                    kept=kept,
                )
            )
        found += self.missing_by.get((kind, target_id), [])
        for target in found:
            obje = line.add("OBJE", target.xref, verbatim=True)
            if target.crop is not None:
                crop = obje.add("CROP" if self.v7 else "_CROP")
                for part, number in zip(
                    ("TOP", "LEFT", "HEIGHT", "WIDTH"), target.crop, strict=True
                ):
                    crop.add(part, str(max(0, int(number))))
            obje.put("TITL", target.title)
            if target.primary:
                obje.add(target.prim_tag, "Y")
            if isinstance(target.kept, dict):
                data = target.kept.get("data") or {}
                if data.get("orig", {}).get("titl") and target.title is None:
                    obje.add("TITL", data["orig"]["titl"])
                self.keep(obje, target.kept, "OBJE_LINK")
            else:
                self.keep(obje, target.kept, "OBJE_LINK")

    # -- events ----------------------------------------------------------------------------

    def _ordered(self, items: list[tuple[Event, bool]], *, life: bool) -> list[Event]:
        """Claims of one kind together, the preferred one first; the kinds by
        the order of their lead claim (a person's in a life's frame, ``life``; a
        family's chronological). Ties go by data, then by id."""

        groups: dict[tuple, list[tuple[Event, bool]]] = defaultdict(list)
        for event, preferred in items:
            groups[(event.type, (event.custom_type or "").casefold() or None)].append(
                (event, preferred)
            )

        def key(event: Event) -> tuple:
            order = event_rules.in_life if life else event_rules.chronological
            value = event_date(event)
            return (
                *order(value, event.type, event.custom_type),
                event.date_sort_key or 0,
                event.id,
            )

        ordered = []
        for group_key, members in groups.items():
            members.sort(key=lambda pair: key(pair[0]))
            lead = next((pair for pair in members if pair[1]), members[0])
            rest = [pair[0] for pair in members if pair is not lead]
            ordered.append((key(lead[0])[:-1], group_key[0], group_key[1] or "", [lead[0], *rest]))
        ordered.sort(key=lambda entry: entry[:3])
        return [event for entry in ordered for event in entry[3]]

    def _tag(self, event: Event, family: bool, orig: dict) -> str:
        table = mapping.FAMILY_EVENTS if family else mapping.INDIVIDUAL_EVENTS
        wanted = orig.get("tag")
        if wanted:
            if wanted in ("EVEN", "FACT"):
                same = event.type == "custom" or event.type in EVEN_WORDS
            elif table.get(wanted):
                same = table[wanted] == event.type
            else:
                custom = (mapping.FAMILY_CUSTOM_ONLY if family else {}).get(
                    wanted
                ) or mapping.CUSTOM_EVENTS.get(wanted)
                same = event.type == "custom" and (event.custom_type or "") == (custom or "")
            if same and (not self.v7 or check.allowed("FAM" if family else "INDI", wanted)):
                return wanted
        if event.type in EVEN_WORDS or event.type == "custom":
            return "EVEN"
        return (FAMILY_TAGS if family else INDIVIDUAL_TAGS)[event.type]

    def event(self, owner: Line, event: Event, *, family: bool, owner_id: UUID) -> None:
        kept = self._kept("event", event.id)
        orig = self.orig(kept)
        tag = self._tag(event, family, orig)
        structure = check.child_structure("FAM" if family else "INDI", tag) or (
            "FAM_EVENT" if family else "INDI_EVENT"
        )
        line = owner.add(tag)
        attribute = tag in mapping.ATTRIBUTES or tag in ("EVEN", "FACT")
        description_as_value = attribute or (
            not self.v7 and event.type == "custom" and tag in mapping.CUSTOM_EVENTS
        )
        if tag in ("EVEN", "FACT"):
            word = EVEN_WORDS.get(event.type) or event.custom_type or "Event"
            line.value = event.description
            line.add("TYPE", word)
        elif description_as_value:
            line.value = event.description
        elif event.description:
            if orig.get("desc") == "CAUS":
                line.add("CAUS", event.description)
            else:
                line.add("TYPE", event.description)
        value = event_date(event)
        if not attribute and orig.get("value"):
            if self.v7:
                line.add("_VALUE", orig["value"])
            else:
                line.value = orig["value"]
        self.date(line, value)
        date_kept = orig.get("date")
        if date_kept and line.first("DATE") is not None:
            date_line = line.first("DATE")
            for child in date_kept.get("c", []) or []:
                if child.get("t") not in ("PHRASE", "_PHRASE"):
                    date_line.children.append(  # type: ignore[union-attr]
                        self.raw(
                            child, "DATE", kept.import_id if kept else None, date_line.children
                        )  # type: ignore[union-attr]
                    )
        self.place(line, event.place_id, event.place_text, record_day(event), orig.get("plac"))
        if not attribute and not line.value and (orig.get("y") or not line.children):
            # An event known to have happened, with nothing more about it.
            line.value = "Y"
        self.notes(line, event.note)
        self.citations(line, ("event", event.id))
        self.objects(line, "event", event.id)
        self._associations(line, event, orig, owner_id, kept)
        self.keep(line, kept, structure)

    def _associations(self, line: Line, event: Event, orig: dict, owner_id: UUID, kept) -> None:
        import_id = kept.import_id if kept else None
        principals = [
            row
            for row in self.snapshot.participants.get(event.id, [])
            if row.role == "principal" and row.person_id is not None
        ]
        for row in self.snapshot.participants.get(event.id, []):
            if row.person_id is None or row.person_id == owner_id:
                continue
            if row.role == "principal" and principals and principals[0].person_id == owner_id:
                self._asso(line, row.person_id, "principal", None, import_id)
                continue
            if row.role == "principal":
                continue
            if self._indi_asso(orig, row.person_id, import_id) is not None:
                continue  # written on the person, where it came from
            raw = self._asso_raw(orig.get("asso"), row.person_id, import_id)
            self._asso(line, row.person_id, row.role, raw, import_id)

    def _asso_raw(self, found: dict | None, person_id: UUID, import_id: UUID | None) -> dict | None:
        if not found or import_id is None:
            return None
        xref = self.xref("person", person_id)
        for pointer, raw in found.items():
            if self.xrefs.imported.get((import_id, pointer)) == xref:
                return raw
        return None

    def _indi_asso(self, orig: dict, person_id: UUID, import_id: UUID | None) -> dict | None:
        return self._asso_raw(orig.get("indi_asso"), person_id, import_id)

    def _asso(self, line: Line, person_id: UUID, role: str, raw: dict | None, import_id) -> None:
        asso = line.add("ASSO", self.xref("person", person_id), verbatim=True)
        written = None
        if raw is not None:
            for child in raw.get("c", []) or []:
                if child.get("t") in ("ROLE", "RELA"):
                    written = (child.get("v") or "").strip() or None
                    phrase = next(
                        (p.get("v") for p in child.get("c", []) or [] if p.get("t") == "PHRASE"),
                        None,
                    )
                    if written and written.upper() == "OTHER" and phrase:
                        written = phrase.strip()
        if self.v7:
            code = ROLE_V7.get(role)
            if code is None:
                role_line = asso.add("ROLE", "OTHER")
                phrase = written if role == "other" and written else ROLE_WORDS[role]
                if role != "other" or (written and written.upper() != "OTHER"):
                    role_line.add("PHRASE", phrase)
            else:
                asso.add("ROLE", code)
        else:
            word = written if written and role == "other" else ROLE_WORDS[role]
            asso.add("RELA", word)
        if raw is not None:
            for child in raw.get("c", []) or []:
                if child.get("t") not in ("ROLE", "RELA"):
                    asso.children.append(self.raw(child, "ASSO", import_id, asso.children))

    # -- names ---------------------------------------------------------------------------------

    def _name_type(self, name: PersonName, orig: dict) -> tuple[str | None, str | None]:
        written = orig.get("type")
        if written:
            mapped = mapping.NAME_TYPES.get(written.upper())
            if mapped is None and written.upper() == "OTHER":
                mapped = mapping.NAME_TYPES.get((orig.get("type_phrase") or "").upper())
            if (mapped or "other") == name.type:
                if not self.v7:
                    return written, None
                if written.upper() in check.ENUMS[("NAME", "TYPE")]:
                    return written.upper(), orig.get("type_phrase")
                return "OTHER", orig.get("type_phrase") or written
        if self.v7:
            if name.type == "birth":
                return None, None
            if name.type == "religious":
                return "OTHER", "Religious"
            return NAME_TYPE_V7.get(name.type, "OTHER"), None
        if name.type == "birth":
            return None, None
        return NAME_TYPE_551.get(name.type, "other"), None

    def _name_value(self, given: str | None, surname: str | None, suffix: str | None) -> str:
        parts = [given] if given else []
        if surname or suffix:
            parts.append(f"/{surname or ''}/")
        if suffix:
            parts.append(suffix)
        return " ".join(parts)

    def _pieces(self, line: Line, name: PersonName, orig: dict, given_style: bool) -> None:
        given = name.given
        if given_style and name.patronymic:
            given = f"{given} {name.patronymic}" if given else name.patronymic
        line.put("NPFX", name.prefix)
        line.put("GIVN", given)
        line.put("NICK", name.nickname)
        line.put("SPFX", orig.get("spfx"))
        line.put("SURN", name.surname)
        line.put("NSFX", name.suffix)
        if name.patronymic and not given_style:
            tag = orig.get("patr") if orig.get("patr") not in (None, "given") else "_PATR"
            line.add(tag, name.patronymic)

    def names(self, indi: Line, person: Person) -> None:
        rows = self.snapshot.names.get(person.id, [])
        if not rows:
            return
        primary: Line | None = None
        primary_name: PersonName | None = None
        for name in rows:
            kept = self._kept("name", name.id)
            orig = self.orig(kept)
            nested = primary is not None and self._nest(name, orig, primary_name)
            if nested:
                self._nested(primary, name, orig, kept)  # type: ignore[arg-type]
                continue
            given_style = orig.get("patr") == "given"
            given = name.given
            if name.patronymic:
                given = f"{given} {name.patronymic}" if given else name.patronymic
            line = indi.add("NAME", self._name_value(given, name.surname, name.suffix))
            type_value, phrase = self._name_type(name, orig)
            if type_value:
                type_line = line.add("TYPE", type_value)
                if phrase and self.v7:
                    type_line.add("PHRASE", phrase)
            self._pieces(line, name, orig, given_style)
            self.notes(line, name.note)
            self.citations(line, ("name", name.id))
            self.keep(line, kept, "NAME")
            if not orig.get("variant") and not orig.get("from"):
                primary, primary_name = line, name

    def _nest(self, name: PersonName, orig: dict, primary: PersonName | None) -> bool:
        if primary is None or name.note or self.snapshot.citations.get(("name", name.id)):
            return False
        if orig.get("variant"):
            return name.type == "other"
        source = orig.get("from")
        if self.v7 or source not in ("_MARNM", "_AKA", "_AKAN"):
            return False
        if name.prefix or name.suffix or name.nickname:
            return False
        if source == "_MARNM":
            return (
                name.type == "married"
                and name.given == primary.given
                and name.patronymic == primary.patronymic
                and bool(name.surname)
            )
        return name.type == "also_known_as" and not name.patronymic

    def _nested(self, line: Line, name: PersonName, orig: dict, kept) -> None:
        source = orig.get("from")
        if source == "_MARNM":
            line.add("_MARNM", name.surname)
            return
        if source in ("_AKA", "_AKAN"):
            line.add(source, self._name_value(name.given, name.surname, None))
            return
        given = name.given
        variant = orig.get("variant")
        if self.v7:
            tran = line.add("TRAN", self._name_value(given, name.surname, name.suffix))
            tran.add("LANG", orig.get("lang") or "und")
        else:
            tran = line.add(variant, self._name_value(given, name.surname, name.suffix))
            tran.put("TYPE", orig.get("type"))
        tran.put("NPFX", name.prefix)
        tran.put("GIVN", name.given)
        tran.put("NICK", name.nickname)
        tran.put("SURN", name.surname)
        tran.put("NSFX", name.suffix)
        if name.patronymic:
            tran.add("_PATR", name.patronymic)
        if not self.v7 and orig.get("lang"):
            tran.add("LANG", orig["lang"])
        self.keep(tran, kept, "NAME_TRAN")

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
        self.notes(indi, person.biography)
        self.citations(indi, ("person", person.id))
        self.objects(indi, "person", person.id)
        self.keep(indi, kept, "INDI")
        for row in snap.merged_kept.get(("person", person.id), []):
            self.keep(indi, row, "INDI")
        return indi

    def _famc(self, indi: Line, link: FamilyChild) -> None:
        famc = indi.add("FAMC", self.xref("family", link.family_id), verbatim=True)
        kept = self._kept("child", link.child_id, link.family_id)
        if link.relation1 == link.relation2:
            relation = link.relation1
            if relation != "birth" or self.orig(kept).get("pedi"):
                if self.v7 and relation not in PEDIGREE_V7:
                    famc.add("PEDI", "OTHER").add("PHRASE", PEDIGREE_WORDS[relation])
                elif self.v7:
                    famc.add("PEDI", PEDIGREE_V7[relation])
                else:
                    famc.add("PEDI", relation)
        else:
            famc.add("_FREL", PEDIGREE_WORDS[link.relation1])
            famc.add("_MREL", PEDIGREE_WORDS[link.relation2])
        self.citations(
            famc, ("child", link.family_id, link.child_id), "_SOUR" if self.v7 else "SOUR"
        )
        self.keep(famc, kept, "FAMC")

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
        self.notes(line, family.note)
        self.citations(line, ("family", family.id))
        self.objects(line, "family", family.id)
        self.keep(line, kept, "FAM")
        for row in snap.merged_kept.get(("family", family.id), []):
            self.keep(line, row, "FAM")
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
        self.notes(line, source.note)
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
        self.notes(line, repo.note)
        self.keep(line, kept, "REPO")
        return line

    def media_record(self, media: Media) -> Line:
        kept = self._kept("media", media.id)
        data = (kept.data or {}) if kept else {}
        line = Line("OBJE", xref=self.xref("media", media.id))
        path = self.media_paths.get(media.id) or data.get("path") or f"media/{media.file_name}"
        media_type = media.content_type.split(";")[0].strip()
        file_line = line.add("FILE", self._file_value(path))
        file_line.add(
            "FORM",
            media_type if self.v7 else (data.get("form") or FORM_WORDS.get(media_type, "")) or None,
        )
        file_line.put("TITL", media.title)
        self.notes(line, media.description)
        line.add("_KIND", media.kind)
        value = _media_date(media)
        if value is not None:
            self.date(line, value, "_DATE")
        if media.place_id is not None:
            self.place(line, media.place_id, None, value.earliest if value else None, tag="_PLAC")
        self.keep(line, kept, "OBJE")
        return line

    def missing_record(self, item: MissingMedia) -> Line:
        line = Line("OBJE", xref=self.xref("missing", item.id))
        file_line = line.add("FILE", self._file_value(item.path))
        form = (
            item.form or posixpath.splitext(item.path.replace("\\", "/"))[1].lstrip(".")
        ).lower()
        if self.v7:
            media_type = form if "/" in form else FORM_TYPES.get(form, "application/octet-stream")
            file_line.add("FORM", media_type)
        else:
            file_line.put("FORM", FORM_WORDS.get(form, form) or None)
        file_line.put("TITL", item.title)
        data = item.data or {}
        self.notes(line, data.get("note"))
        line.put("_KIND", data.get("kind"))
        if data.get("date"):
            try:
                self.date(line, dates.parse(data["date"]), "_DATE")
            except dates.DateError, ValueError:
                line.add("_DATE", data["date"])
        if data.get("place"):
            line.add("_PLAC", data["place"])
        self.keep(line, {"data": data, "import_id": item.import_id}, "OBJE")
        return line

    def _file_value(self, path: str) -> str:
        if not self.v7:
            return path
        if _SCHEME.match(path):
            return path
        if _DRIVE.match(path) or path.startswith("\\\\"):
            return "file:///" + quote(path.replace("\\", "/").lstrip("/"), safe=_URL_SAFE)
        if path.startswith("/"):
            return "file://" + quote(path, safe=_URL_SAFE)
        # Already a URL (a 7.0 file's), or a relative path: only what a URL
        # cannot hold is escaped, so writing it again changes nothing.
        return quote(path.replace("\\", "/"), safe=_URL_SAFE)

    def other(self, row: GedcomRecord) -> Line | None:
        raw = (row.data or {}).get("raw")
        if not raw:
            return None
        line = self.raw({**raw, "x": None}, "FILE_ROOT" if self.v7 else None, row.import_id, [])
        line.xref = self.xref("record", row.id)
        return line

    # -- the file ---------------------------------------------------------------------------------

    def header(self) -> Line:
        head = Line("HEAD")
        if self.v7:
            head.add("GEDC").add("VERS", "7.0")
            schema = head.add("SCHMA")
            for tag in EXTENSION_TAGS:
                schema.add("TAG", f"{tag} {EXTENSION_URI}{tag.lower()}")
        source = head.add("SOUR", PRODUCT)
        source.add("VERS", PRODUCT_VERSION)
        source.add("NAME", PRODUCT_NAME)
        day = head.add("DATE", f"{self.now.day} {dates.MONTHS[self.now.month - 1]} {self.now.year}")
        day.add("TIME", self.now.strftime("%H:%M:%S"))
        if not self.v7:
            head.add("SUBM", self.submitter, verbatim=True)
            gedc = head.add("GEDC")
            gedc.add("VERS", "5.5.1")
            gedc.add("FORM", "LINEAGE-LINKED")
            head.add("CHAR", "UTF-8")
        return head

    def records(self) -> Iterator[Line]:
        snap = self.snapshot
        self.media_by_id = {media.id: media for media in snap.media}
        others = [line for row in snap.records if (line := self.other(row)) is not None]
        submitters = [line for line in others if line.tag == "SUBM"]
        self.submitter = submitters[0].xref if submitters else None
        generated = None
        if not self.v7 and self.submitter is None:
            self.submitter = self._fresh_submitter()
            generated = Line("SUBM", xref=self.submitter)
            generated.add("NAME", PRODUCT_NAME)
        yield self.header()
        if generated is not None:
            yield generated
        yield from submitters
        for kind, rows, build in (
            ("person", snap.people, self.person),
            ("family", snap.families, self.family),
            ("source", snap.sources, self.source),
            ("repository", snap.repositories, self.repository),
            ("media", snap.media, self.media_record),
        ):
            for row in sorted(rows, key=lambda row, kind=kind: _natural(self.xref(kind, row.id))):
                yield build(row)
        for item in sorted(snap.missing, key=lambda item: _natural(self.xref("missing", item.id))):
            yield self.missing_record(item)
        yield from (line for line in others if line.tag != "SUBM")
        yield Line("TRLR")

    def _fresh_submitter(self) -> str:
        number = 1
        while f"@U{number}@" in self.xrefs.used:
            number += 1
        self.xrefs.used.add(f"@U{number}@")
        return f"@U{number}@"

    def text_lines(self) -> Iterator[str]:
        for record in self.records():
            yield from lines([record], v7=self.v7)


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


def _source_date(source: Source) -> dates.GenealogicalDate | None:
    return event_date(source)  # type: ignore[arg-type]


def _media_date(media: Media) -> dates.GenealogicalDate | None:
    return event_date(media)  # type: ignore[arg-type]


def zip_name(media: Media, used: set[str]) -> str:
    """The file's path inside a GEDZIP: ``media/<its name>``, numbered when taken."""

    name = decode.clean_name(media.file_name, media.kind) or "file"
    stem, extension = posixpath.splitext(name)
    candidate = f"media/{name}"
    number = 1
    while candidate.casefold() in used:
        number += 1
        candidate = f"media/{stem}-{number}{extension}"
    used.add(candidate.casefold())
    return candidate


__all__ = ["EXTENSION_TAGS", "VERSIONS", "Exporter", "Snapshot", "load", "zip_name"]
