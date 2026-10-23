"""A parsed GEDCOM file as the archive's records, before anything is stored.

Every INDI, FAM, SOUR, REPO and OBJE becomes a plain record here; NOTE and
SNOTE records are inlined where they are pointed to. What the archive has
no column for is never dropped: the line and everything under it stays on
its record as raw GEDCOM (``Raw``) with an anchor, and the export writes it
back where it came from. Small facts the export needs to write the record
the way it was written (``CHR`` rather than ``BAPM``, a name ``TYPE`` the
archive calls "other") go into ``orig``.

The mapping counts what it did in ``Report`` (unknown tags, dates kept as
phrases, broken pointers, clamped values) for the import's review screen.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from app.domain import dates, names
from app.domain.gedcom.lines import GedcomError, Node, Parsed, is_v7
from app.domain.people import SINGLE_EVENT_TYPES

# Column sizes and contract maxima the import clamps to.
MAX_NAMES = 50
MAX_CHILDREN = 100
MAX_CITATIONS = 50
MAX_PARTICIPANTS = 50
NAME_PART = 200
NAME_AFFIX = 100
NOTE = 20_000
BIOGRAPHY = 200_000
SHORT_TEXT = 500
CUSTOM_TYPE = 100
AUTHOR = 300
CALL_NUMBER = 200
PAGE = 200
REPOSITORY_NAME = 300
SHORT_NAME = 50
ADDRESS = 1000
URL = 2000
FILE_PATH = 1000
# FILE lines read per OBJE, media links per owner and per file: every
# pointer to an OBJE links each of its files, so both are bounded.
MAX_FILES = 10
MAX_MEDIA_REFS = 200
MAX_MEDIA_REFS_TOTAL = 200_000
# The text the mapping may keep in total, in characters: a shared NOTE is
# copied onto every record that points to it.
MAX_MAPPED_TEXT = 96 * 1024 * 1024
# Examples kept per warning.
EXAMPLES = 5

SEX = {"M": "male", "F": "female", "X": "other", "U": "unknown"}
INDIVIDUAL_EVENTS = {
    "BIRT": "birth",
    "CHR": "baptism",
    "BAPM": "baptism",
    "DEAT": "death",
    "BURI": "burial",
    "CREM": "cremation",
    "RESI": "residence",
    "OCCU": "occupation",
    "EDUC": "education",
    "EMIG": "emigration",
    "IMMI": "immigration",
    "CENS": "census",
    "_MILT": "military_service",
    "_MILI": "military_service",
    "_MIL": "military_service",
    "_MILITARY": "military_service",
    "_MILITARY_SERVICE": "military_service",
    "_MDCL": None,
}
FAMILY_EVENTS = {
    "MARR": "marriage",
    "DIV": "divorce",
    "ENGA": "engagement",
    "ANUL": "annulment",
    "_SEPR": "separation",
    "_SEP": "separation",
    "SEPR": "separation",
}
# Standard tags the archive has no type for: custom events under these names.
CUSTOM_EVENTS = {
    "ADOP": "Adoption",
    "BARM": "Bar mitzvah",
    "BASM": "Bat mitzvah",
    "BLES": "Blessing",
    "CHRA": "Adult christening",
    "CONF": "Confirmation",
    "FCOM": "First communion",
    "ORDN": "Ordination",
    "NATU": "Naturalisation",
    "PROB": "Probate",
    "WILL": "Will",
    "GRAD": "Graduation",
    "RETI": "Retirement",
    "CAST": "Caste",
    "DSCR": "Physical description",
    "IDNO": "Identity number",
    "NATI": "Nationality",
    "NCHI": "Number of children",
    "NMR": "Number of marriages",
    "PROP": "Property",
    "RELI": "Religion",
    "SSN": "Social security number",
    "TITL": "Title",
    "FACT": "Fact",
    "_DEG": "Degree",
    "_MDCL": "Medical condition",
    "MARB": "Marriage banns",
    "MARC": "Marriage contract",
    "MARL": "Marriage licence",
    "MARS": "Marriage settlement",
    "DIVF": "Divorce filed",
}
FAMILY_CUSTOM_ONLY = {"CENS": "Census", "RESI": "Residence", "NCHI": "Number of children"}
# Attributes: their value is the fact (OCCU Teacher), kept as the description.
ATTRIBUTES = {
    "OCCU", "EDUC", "RELI", "TITL", "CAST", "DSCR", "IDNO", "NATI", "NCHI",
    "NMR", "PROP", "SSN", "FACT", "_DEG", "_MDCL", "RESI",
}  # fmt: skip
NAME_TYPES = {
    "BIRTH": "birth",
    "MAIDEN": "birth",
    "MARRIED": "married",
    "AKA": "also_known_as",
    "ALSO KNOWN AS": "also_known_as",
    "RELIGIOUS": "religious",
}
PATRONYMIC_TAGS = ("_PATR", "_PATRONYMIC", "_PATRN", "_PATRONYM", "_FATHERNAME")
ALIAS_TAGS = ("_AKA", "_AKAN")
NAME_VARIANT_TAGS = ("ROMN", "FONE", "TRAN")
PEDIGREE = {
    "BIRTH": "birth",
    "NATURAL": "birth",
    "ADOPTED": "adopted",
    "ADOPTION": "adopted",
    "FOSTER": "foster",
    "STEP": "step",
    "STEPCHILD": "step",
    "UNKNOWN": "unknown",
}
QUALITY = {"3": "primary", "2": "secondary", "1": "questionable", "0": "unreliable"}
ROLES = {
    "GODP": "godparent",
    "GODPARENT": "godparent",
    "GODFATHER": "godparent",
    "GODMOTHER": "godparent",
    "SPONSOR": "godparent",
    "WITN": "witness",
    "WITNESS": "witness",
    "OFFICIATOR": "officiant",
    "OFFICIANT": "officiant",
    "CLERGY": "officiant",
    "PRIEST": "officiant",
    "INFORMANT": "informant",
    "PRINCIPAL": "principal",
    "OTHER": "other",
}
# Words for a godparent in an INDI-level ASSO's RELA (5.5.1): the link
# becomes a participant of the person's baptism.
_GODPARENT_WORDS = re.compile(
    r"god|sponsor|pate|parrain|marraine|крестн|хрещен|хресн|кум", re.IGNORECASE
)
MEDIA_KINDS_BY_FORM = {"pdf": "document", "txt": "document", "text": "document"}
SOURCE_KINDS_BY_MEDIUM = {
    "BOOK": "book",
    "CENSUS": "census",
    "NEWSPAPER": "newspaper",
    "MAGAZINE": "newspaper",
    "PHOTO": "photo",
    "ELECTRONIC": "website",
    "TOMBSTONE": "other",
    "MANUSCRIPT": "other",
    "CHURCH": "church_record",
}
# The archive's own source kinds, as the export writes them (``_TYPE census``).
SOURCE_KINDS = (
    "church_record", "civil_record", "census", "military_record", "letter", "interview",
    "photo", "newspaper", "book", "website", "other",
)  # fmt: skip
MEDIA_KINDS = ("photo", "scan", "document")
# Event types GEDCOM has no tag for, written as ``EVEN`` + ``TYPE``.
EVEN_TYPES = {"move": "move"}
# Tags handled by the line parser or by the header, never kept.
_HANDLED_RECORDS = {"HEAD", "TRLR", "NOTE", "SNOTE"}
_PATRONYMIC = re.compile(
    r"(ович|евич|ьович|йович|івич|ич|овна|евна|івна|ївна|ична|інічна|ївич)$", re.IGNORECASE
)
_LAT = re.compile(r"^([NS])?\s*(-?\d+(?:[.,]\d+)?)\s*([NS])?$", re.IGNORECASE)
_LON = re.compile(r"^([EW])?\s*(-?\d+(?:[.,]\d+)?)\s*([EW])?$", re.IGNORECASE)


# -- the records ----------------------------------------------------------------


Raw = dict  # {"t": tag, "v": value?, "x": xref?, "c": [Raw, …]}


def raw(node: Node) -> Raw:
    """The line and everything under it, as JSON-ready data."""

    def one(item: Node) -> Raw:
        out: Raw = {"t": item.tag}
        if item.value is not None:
            out["v"] = item.value
        if item.xref is not None:
            out["x"] = item.xref
        return out

    top = one(node)
    pending = [(node, top)]
    while pending:
        item, out = pending.pop()
        if item.children:
            out["c"] = []
            for child in item.children:
                child_out = one(child)
                out["c"].append(child_out)
                pending.append((child, child_out))
    return top


@dataclass
class Kept:
    """Raw lines kept on a record and the hints to write it back."""

    ext: list[Raw] = field(default_factory=list)
    orig: dict = field(default_factory=dict)

    def data(self) -> dict | None:
        out = {}
        if self.ext:
            out["ext"] = self.ext
        if self.orig:
            out["orig"] = self.orig
        return out or None


@dataclass
class CitationRec(Kept):
    source_xref: str | None = None
    # A 5.5.1 inline source (``SOUR text``): its own new source.
    inline_title: str | None = None
    page: str | None = None
    quality: str | None = None
    excerpt: str | None = None
    note: str | None = None


@dataclass
class MediaRef(Kept):
    key: str = ""
    # The rectangle in pixels: top, left, height, width (GEDCOM 7 CROP).
    crop: tuple[float, float, float, float] | None = None
    primary: bool = False


@dataclass
class MediaRec(Kept):
    key: str = ""
    xref: str | None = None
    path: str = ""
    form: str | None = None
    title: str | None = None
    note: str | None = None
    # The export's own lines: the media kind, its date and place.
    kind: str | None = None
    date: dates.GenealogicalDate | None = None
    place: PlaceRef | None = None


@dataclass
class PlaceRef:
    text: str
    # Jurisdictions from the smallest to the largest.
    parts: list[str]
    form: list[str] | None = None
    latitude: float | None = None
    longitude: float | None = None


@dataclass
class Participant:
    xref: str
    role: str


@dataclass
class EventRec(Kept):
    type: str = "custom"
    custom_type: str | None = None
    date: dates.GenealogicalDate | None = None
    date_text: str | None = None
    place: PlaceRef | None = None
    description: str | None = None
    note: str | None = None
    citations: list[CitationRec] = field(default_factory=list)
    media: list[MediaRef] = field(default_factory=list)
    participants: list[Participant] = field(default_factory=list)


@dataclass
class NameRec(Kept):
    type: str = "birth"
    given: str | None = None
    patronymic: str | None = None
    surname: str | None = None
    prefix: str | None = None
    suffix: str | None = None
    nickname: str | None = None
    note: str | None = None
    citations: list[CitationRec] = field(default_factory=list)


@dataclass
class ChildOf(Kept):
    family_xref: str = ""
    relation1: str = "birth"
    relation2: str = "birth"
    citations: list[CitationRec] = field(default_factory=list)


@dataclass
class PersonRec(Kept):
    xref: str = ""
    sex: str = "unknown"
    names: list[NameRec] = field(default_factory=list)
    events: list[EventRec] = field(default_factory=list)
    biography: str | None = None
    child_of: list[ChildOf] = field(default_factory=list)
    partner_in: list[str] = field(default_factory=list)
    citations: list[CitationRec] = field(default_factory=list)
    media: list[MediaRef] = field(default_factory=list)
    # ``_LIVING Y`` / ``N``: the archive's living override.
    living: bool | None = None
    line: int = 0


@dataclass
class FamilyRec(Kept):
    xref: str = ""
    partner1: str | None = None
    partner2: str | None = None
    children: list[str] = field(default_factory=list)
    kind: str = "unknown"
    events: list[EventRec] = field(default_factory=list)
    note: str | None = None
    citations: list[CitationRec] = field(default_factory=list)
    media: list[MediaRef] = field(default_factory=list)


@dataclass
class RepositoryRec(Kept):
    xref: str = ""
    name: str = ""
    short_name: str | None = None
    address: str | None = None
    url: str | None = None
    note: str | None = None


@dataclass
class SourceRec(Kept):
    xref: str = ""
    title: str = ""
    kind: str = "other"
    author: str | None = None
    repository_xref: str | None = None
    call_number: str | None = None
    date: dates.GenealogicalDate | None = None
    place: PlaceRef | None = None
    url: str | None = None
    note: str | None = None
    media: list[MediaRef] = field(default_factory=list)


@dataclass
class Header:
    gedcom_version: str | None = None
    program: str | None = None
    program_name: str | None = None
    program_version: str | None = None
    char: str | None = None
    language: str | None = None
    place_form: list[str] | None = None


@dataclass
class Report:
    """What the mapping saw: counts and a few examples per warning."""

    counts: Counter = field(default_factory=Counter)
    examples: dict[str, list[str]] = field(default_factory=dict)
    tags: Counter = field(default_factory=Counter)

    def warn(self, code: str, example: str | None = None) -> None:
        self.counts[code] += 1
        if example is not None:
            found = self.examples.setdefault(code, [])
            if len(found) < EXAMPLES and example not in found:
                found.append(example[:200])


@dataclass
class Archive:
    header: Header
    people: list[PersonRec]
    families: list[FamilyRec]
    sources: list[SourceRec]
    repositories: list[RepositoryRec]
    media: list[MediaRec]
    # Records of a kind the archive does not have (SUBM, custom ``_xxx``).
    other_records: list[Raw]
    report: Report


# -- helpers ---------------------------------------------------------------------


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text)


# A run of whitespace holding a line break or a tab: one space in a value
# that is one line (a name, a title, a place).
_BREAK_RUN = re.compile(r"\s*[\t\n\v\f\r\x85\u2028\u2029]\s*")


def one_line(text: str) -> str:
    """``text`` as one line: line breaks and tabs (CONT, or raw in the value)
    become a space, other control characters go."""

    joined = _BREAK_RUN.sub(" ", text)
    return "".join(char for char in joined if unicodedata.category(char) != "Cc")


DATE_PHRASES = ("PHRASE", "_PHRASE")


def date_phrase(node: Node) -> Node | None:
    """The words of a DATE: ``PHRASE`` in 7.0, ``_PHRASE`` in a 5.5.1 file
    (which has no PHRASE of its own)."""
    return node.first("PHRASE") or node.first("_PHRASE")


class _Mapper:
    def __init__(self, parsed: Parsed) -> None:
        self.parsed = parsed
        self.v7 = is_v7(parsed.version)
        self.report = Report()
        self.index: dict[str, Node] = {}
        for record in parsed.records:
            if record.xref is not None:
                if record.xref in self.index:
                    self.report.warn("duplicate_xref", record.xref)
                    continue
                self.index[record.xref] = record
        self.media: dict[str, MediaRec] = {}
        self.media_order: list[MediaRec] = []
        self.header = Header()
        self._inline_media = 0
        self._media_refs = 0
        self._text = 0

    # -- small values --------------------------------------------------------

    def cut(self, text: str | None, limit: int, what: str) -> str | None:
        if text is None:
            return None
        text = text.strip()
        if not text:
            return None
        if len(text) > limit:
            self.report.warn("value_cut", f"{what}: {text[:40]}…")
            text = text[:limit].rstrip()
        self._text += len(text)
        if self._text > MAX_MAPPED_TEXT:
            raise GedcomError("too_much_text", "The file holds more text than allowed")
        return text

    def joined(self, text: str, what: str) -> str:
        """``text`` as one line; a value that was not is counted."""

        single = one_line(text)
        if single != text:
            self.report.warn("line_joined", f"{what}: {single.strip()[:40]}")
        return single

    def line(self, text: str | None, limit: int, what: str) -> str | None:
        """A one-line value (a name, a title, a locator), cut to ``limit``."""

        return None if text is None else self.cut(self.joined(text, what), limit, what)

    def keep(self, target: Kept, node: Node, where: str) -> None:
        """Keep a line the archive has no column for."""

        target.ext.append(raw(node))
        self.report.tags[node.tag] += 1
        if not node.tag.startswith("_") and node.tag not in _QUIET_STANDARD:
            self.report.warn("unknown_tag", f"{where}: {node.tag}")

    def note_text(self, node: Node) -> str | None:
        """A NOTE / SNOTE line's text: its own, or the record it points to."""

        pointer = node.pointer
        if pointer is None:
            return node.value
        record = self.index.get(pointer)
        if record is None or record.tag not in ("NOTE", "SNOTE"):
            self.report.warn("broken_pointer", f"NOTE {pointer}")
            return None
        return record.value

    def notes(self, nodes: list[Node], limit: int = NOTE) -> str | None:
        """The notes' texts joined, up to a little over ``limit`` characters
        (the caller cuts to it)."""

        texts: list[str] = []
        size = 0
        for node in nodes:
            text = self.note_text(node)
            if not text:
                continue
            texts.append(text[: limit + 1])
            size += len(texts[-1]) + 2
            if size > limit:
                break
        return "\n\n".join(texts) if texts else None

    def date(
        self, node: Node | None, where: str
    ) -> tuple[dates.GenealogicalDate | None, str | None]:
        if node is None:
            return None, None
        phrase_node = date_phrase(node)
        if node.value is None:
            # 7.0: a date known only as words is an empty DATE with a PHRASE.
            phrase = self.cut(phrase_node.value, SHORT_TEXT, "date phrase") if phrase_node else None
            return (dates.GenealogicalDate(phrase=phrase), None) if phrase else (None, None)
        text = node.value.strip()
        try:
            value = dates.parse(text)
            # A PHRASE line holds the words (all of them, where the export
            # had to shorten the ones in a long 5.5.1 DATE).
            if phrase_node is not None and phrase_node.value:
                value = dates.GenealogicalDate(
                    value.qualifier, value.start, value.end, value.calendar,
                    self.cut(phrase_node.value, SHORT_TEXT, "date phrase"),
                )  # fmt: skip
        except dates.DateError, ValueError, OverflowError:
            phrase = self.cut(text, SHORT_TEXT, "date") or text[:SHORT_TEXT]
            value = self._local_date(text, phrase, where)
        return value, text

    def _local_date(self, text: str, phrase: str, where: str) -> dates.GenealogicalDate:
        """Not a GEDCOM date: one the date field reads (``07.07.2012``, ``07.2012``,
        ``2012-07-07``, ``7 липня 2012 р.``) is that date, the words as written its
        phrase; anything else is the phrase alone."""

        try:
            read = dates.read(text)
            dates.validate(read)
        except dates.DateError, ValueError, OverflowError:
            self.report.warn("date_as_phrase", f"{where}: {text}")
            return dates.GenealogicalDate(phrase=phrase)
        if read.start is None:
            self.report.warn("date_as_phrase", f"{where}: {text}")
            return dates.GenealogicalDate(phrase=phrase)
        self.report.warn("date_local_form", f"{where}: {text} → {dates.display(read)}")
        return dates.GenealogicalDate(read.qualifier, read.start, read.end, read.calendar, phrase)

    def place(self, node: Node | None) -> PlaceRef | None:
        if node is None or not node.value:
            return None
        text = self.joined(node.value, "place").strip()[:SHORT_TEXT]
        parts = [part.strip() for part in text.split(",")]
        parts = [part[:SHORT_TEXT] for part in parts if part][:16]
        form_text = node.text("FORM")
        form = (
            [part.strip() for part in form_text.split(",")] if form_text else self.header.place_form
        )
        ref = PlaceRef(text=text, parts=parts, form=form)
        map_node = node.first("MAP")
        if map_node is not None:
            latitude = _coordinate(map_node.text("LATI"), _LAT, "S", 90)
            longitude = _coordinate(map_node.text("LONG"), _LON, "W", 180)
            if latitude is not None and longitude is not None:
                ref.latitude, ref.longitude = latitude, longitude
            else:
                self.report.warn("bad_coordinates", text)
        return ref

    def place_ext(self, target: Kept, node: Node | None) -> None:
        """The PLAC's lines beyond FORM and MAP stay on the event."""

        if node is None:
            return
        extra = [child for child in node.children if child.tag not in ("FORM", "MAP")]
        map_node = node.first("MAP")
        if extra or (map_node is not None and any(
            child.tag not in ("LATI", "LONG") for child in map_node.children
        )):  # fmt: skip
            target.orig["plac"] = raw(node)

    # -- citations and media ---------------------------------------------------

    def citation(self, node: Node, where: str) -> CitationRec | None:
        cite = CitationRec()
        pointer = node.pointer
        if pointer is not None:
            record = self.index.get(pointer)
            if record is None or record.tag != "SOUR":
                self.report.warn("broken_pointer", f"{where}: SOUR {pointer}")
                return None
            cite.source_xref = pointer
        else:
            title = self.line(node.value, SHORT_TEXT, "source")
            if title is None:
                self.report.warn("empty_citation", where)
                return None
            cite.inline_title = title
        excerpts = []
        notes: list[Node] = []
        for child in node.children:
            if child.tag == "PAGE":
                cite.page = self.line(child.value, PAGE, "citation page")
            elif child.tag == "QUAY":
                quality = QUALITY.get((child.value or "").strip())
                if quality is None:
                    self.keep(cite, child, where)
                cite.quality = quality
            elif child.tag == "DATA":
                rest = []
                for data in child.children:
                    if data.tag == "TEXT" and data.value:
                        excerpts.append(data.value)
                    else:
                        rest.append(data)
                if rest:
                    kept = Node(child.level, "DATA", child.value, None, child.line, rest)
                    cite.ext.append(raw(kept))
            elif child.tag == "TEXT" and child.value:
                excerpts.append(child.value)
            elif child.tag in ("NOTE", "SNOTE"):
                notes.append(child)
            else:
                self.keep(cite, child, where)
        cite.excerpt = self.cut("\n\n".join(excerpts), NOTE, "citation text") if excerpts else None
        cite.note = self.cut(self.notes(notes), NOTE, "citation note")
        return cite

    def citations(self, nodes: list[Node], where: str) -> list[CitationRec]:
        found = [cite for node in nodes if (cite := self.citation(node, where))]
        if len(found) > MAX_CITATIONS:
            self.report.warn("too_many_citations", where)
            found = found[:MAX_CITATIONS]
        return found

    def _media_from(self, node: Node, xref: str | None) -> list[MediaRec]:
        found = []
        title = node.text("TITL")
        form = node.text("FORM")
        note = self.notes(node.all("NOTE") + node.all("SNOTE"))
        files = node.all("FILE")
        if len(files) > MAX_FILES:
            self.report.warn("too_many_files", xref or "inline OBJE")
            files = files[:MAX_FILES]
        kind = (node.text("_KIND") or "").strip().lower()
        kind = kind if kind in MEDIA_KINDS else None
        media_date, _text = self.date(node.first("_DATE"), xref or "OBJE")
        media_place = self.place(node.first("_PLAC"))
        # A reference's own lines (crop, primary) are read by ``media_ref``.
        mapped = ("FILE", "TITL", "FORM", "NOTE", "SNOTE", "_DATE", "_PLAC")
        if kind is not None:
            mapped += ("_KIND",)
        if xref is None:
            mapped += ("_PRIM", "_PRIMARY", "_POSITION", "CROP", "_CROP")
        rest = [c for c in node.children if c.tag not in mapped]
        for index, file_node in enumerate(files):
            path = (file_node.value or "").strip()
            if not path:
                self.report.warn("media_without_file", xref or "inline OBJE")
                continue
            item = MediaRec(
                key=f"{xref or 'inline'}#{index}" if xref else f"inline:{self._inline_media}",
                xref=xref if index == 0 else None,
                path=path[:FILE_PATH],
                form=file_node.text("FORM") or form,
                title=self.line(file_node.text("TITL") or title, SHORT_TEXT, "media title"),
                note=self.cut(note, NOTE, "media note") if index == 0 else None,
                kind=kind,
                date=media_date if index == 0 else None,
                place=media_place if index == 0 else None,
            )
            self._inline_media += 0 if xref else 1
            form_node = file_node.first("FORM")
            extra = [c for c in file_node.children if c.tag not in ("FORM", "TITL")]
            if form_node is not None:
                extra += [c for c in form_node.children]
            for child in extra:
                self.keep(item, child, "OBJE FILE")
            if index == 0:
                for child in rest:
                    self.keep(item, child, "OBJE")
            found.append(item)
        if not files:
            self.report.warn("media_without_file", xref or "inline OBJE")
        return found

    def media_ref(self, node: Node, where: str) -> list[MediaRef]:
        pointer = node.pointer
        if pointer is not None:
            if pointer not in self.media:
                record = self.index.get(pointer)
                if record is None or record.tag != "OBJE":
                    self.report.warn("broken_pointer", f"{where}: OBJE {pointer}")
                    return []
                items = self._media_from(record, pointer)
                self.media[pointer] = items[0] if items else None  # type: ignore[assignment]
                self.media_order.extend(items)
                # Further FILEs of the record are linked like the first.
                self.media[pointer + "+"] = items[1:]  # type: ignore[assignment]
            first = self.media.get(pointer)
            if first is None:
                return []
            items = [first, *self.media.get(pointer + "+", [])]  # type: ignore[list-item]
            refs = []
            for item in items:
                ref = MediaRef(key=item.key)
                self._ref_details(ref, node, where)
                refs.append(ref)
            return refs
        items = self._media_from(node, None)
        self.media_order.extend(items)
        refs = []
        for item in items:
            ref = MediaRef(key=item.key)
            for child in node.children:
                if child.tag in ("_PRIM", "_PRIMARY") and (child.value or "").upper().startswith(
                    "Y"
                ):
                    ref.primary = True
                elif child.tag == "_POSITION":
                    ref.crop = _position(child.value)
            refs.append(ref)
        return refs

    def _ref_details(self, ref: MediaRef, node: Node, where: str) -> None:
        for child in node.children:
            if child.tag in ("CROP", "_CROP"):
                values = {part.tag: _number(part.value) for part in child.children}
                if all(values.get(key) is not None for key in ("TOP", "LEFT", "HEIGHT", "WIDTH")):
                    ref.crop = (values["TOP"], values["LEFT"], values["HEIGHT"], values["WIDTH"])  # type: ignore[assignment]
                else:
                    self.keep(ref, child, where)
            elif child.tag in ("_PRIM", "_PRIMARY"):
                ref.primary = (child.value or "").upper().startswith("Y")
                ref.orig["prim"] = child.tag
            elif child.tag == "_POSITION":
                ref.crop = _position(child.value)
                if ref.crop is None:
                    self.keep(ref, child, where)
            elif child.tag == "TITL":
                ref.orig["titl"] = child.value
            else:
                self.keep(ref, child, where)

    def media_refs(self, nodes: list[Node], where: str) -> list[MediaRef]:
        refs: list[MediaRef] = []
        for node in nodes:
            if len(refs) >= MAX_MEDIA_REFS or self._media_refs >= MAX_MEDIA_REFS_TOTAL:
                self.report.warn("too_many_media_links", where)
                break
            found = self.media_ref(node, where)[: MAX_MEDIA_REFS - len(refs)]
            self._media_refs += len(found)
            refs.extend(found)
        return refs

    # -- events --------------------------------------------------------------------

    def event(self, node: Node, where: str, *, family: bool) -> EventRec | None:
        tag = node.tag
        table = FAMILY_EVENTS if family else INDIVIDUAL_EVENTS
        event = EventRec()
        if tag == "EVEN" or tag == "FACT":
            event.type = "custom"
            kind = self.line(node.text("TYPE"), CUSTOM_TYPE, "event type")
            event.custom_type = kind or CUSTOM_EVENTS.get(tag) or "Event"
            if kind is None:
                event.orig["no_type"] = True
            elif not family and kind.casefold() in EVEN_TYPES:
                event.type, event.custom_type = EVEN_TYPES[kind.casefold()], None
        elif table.get(tag):
            event.type = table[tag]
        elif family and tag in FAMILY_CUSTOM_ONLY:
            event.type, event.custom_type = "custom", FAMILY_CUSTOM_ONLY[tag]
        elif tag in CUSTOM_EVENTS:
            event.type, event.custom_type = "custom", CUSTOM_EVENTS[tag]
        else:
            return None
        event.orig["tag"] = tag
        value = node.value
        if value is not None and value.strip().upper() == "Y":
            event.orig["y"] = True
        elif value is not None and value.strip():
            if tag in ATTRIBUTES or tag in ("EVEN", "FACT") or event.type == "custom":
                event.description = self.cut(value, SHORT_TEXT, "event value")
            else:
                event.orig["value"] = value
        label = f"{where} {tag}"
        notes: list[Node] = []
        cites: list[Node] = []
        objes: list[Node] = []
        for child in node.children:
            if child.tag == "DATE":
                event.date, event.date_text = self.date(child, label)
                extra = [c for c in child.children if c.tag not in DATE_PHRASES]
                if (
                    extra
                    or date_phrase(child) is not None
                    and event.date
                    and event.date.phrase_only
                ):
                    event.orig["date"] = raw(child)
            elif child.tag == "PLAC":
                event.place = self.place(child)
                self.place_ext(event, child)
            elif child.tag == "TYPE" and tag in ("EVEN", "FACT"):
                continue  # read above: the custom type (or move)
            elif child.tag == "TYPE" and event.description is None and child.value:
                # GEDCOM's word or phrase that classifies the event.
                event.description = self.cut(child.value, SHORT_TEXT, "event type")
                event.orig["desc"] = "TYPE"
            elif child.tag == "_VALUE" and child.value and "value" not in event.orig:
                event.orig["value"] = child.value
            elif child.tag == "CAUS" and event.description is None:
                event.description = self.cut(child.value, SHORT_TEXT, "cause")
                event.orig["desc"] = "CAUS"
            elif child.tag in ("NOTE", "SNOTE"):
                notes.append(child)
            elif child.tag == "SOUR":
                cites.append(child)
            elif child.tag == "OBJE":
                objes.append(child)
            elif child.tag == "ASSO" and child.pointer:
                role_text = (child.text("ROLE") or child.text("RELA") or "").strip()
                role_node = child.first("ROLE")
                if role_text.upper() == "OTHER" and role_node is not None:
                    role_text = (role_node.text("PHRASE") or role_text).strip()
                role = ROLES.get(role_text.upper()) or (
                    "godparent" if _GODPARENT_WORDS.search(role_text) else "other"
                )
                event.participants.append(Participant(child.pointer, role))
                rest = [c for c in child.children if c.tag not in ("ROLE", "RELA")]
                if rest or role == "other" and role_text.upper() not in ("", "OTHER"):
                    event.orig.setdefault("asso", {})[child.pointer] = raw(child)
            else:
                self.keep(event, child, label)
        note = self.notes(notes)
        event.note = self.cut(note, NOTE, "event note")
        event.citations = self.citations(cites, label)
        event.media = self.media_refs(objes, label)
        return event

    # -- names -----------------------------------------------------------------------

    def name(self, node: Node, where: str) -> list[NameRec]:
        name = NameRec()
        value = node.value or ""
        given, surname, suffix = _split_name(value)
        name.given, name.surname, name.suffix = given, surname, suffix
        spfx = None
        variants: list[NameRec] = []
        notes: list[Node] = []
        cites: list[Node] = []
        extra_names: list[NameRec] = []
        for child in node.children:
            tag = child.tag
            if tag == "GIVN":
                name.given = child.value
            elif tag == "SURN":
                name.surname = child.value
            elif tag == "NPFX":
                name.prefix = child.value
            elif tag == "NSFX":
                name.suffix = child.value
            elif tag == "NICK":
                name.nickname = child.value
            elif tag == "SPFX":
                spfx = child.value
            elif tag in PATRONYMIC_TAGS:
                name.patronymic = child.value
                name.orig["patr"] = tag
            elif tag == "TYPE":
                raw_type = (child.value or "").strip()
                mapped = NAME_TYPES.get(raw_type.upper())
                if mapped is None and raw_type.upper() == "OTHER":
                    mapped = NAME_TYPES.get((child.text("PHRASE") or "").strip().upper())
                name.type = mapped or "other"
                if (
                    mapped is None
                    or raw_type.upper() == "MAIDEN"
                    or raw_type != raw_type.upper()
                    and self.v7
                ):
                    name.orig["type"] = raw_type
                phrase = child.text("PHRASE")
                if phrase:
                    name.orig["type_phrase"] = phrase
            elif tag in ("NOTE", "SNOTE"):
                notes.append(child)
            elif tag == "SOUR":
                cites.append(child)
            elif tag == "_MARNM" and child.value:
                married = NameRec(type="married", surname=_strip_slashes(child.value))
                married.orig["from"] = "_MARNM"
                extra_names.append(married)
            elif tag in ALIAS_TAGS and child.value:
                alias_given, alias_surname, _ = _split_name(child.value)
                alias = NameRec(type="also_known_as", given=alias_given, surname=alias_surname)
                alias.orig["from"] = tag
                extra_names.append(alias)
            elif tag in NAME_VARIANT_TAGS and child.value:
                variant = NameRec(type="other")
                variant.given, variant.surname, variant.suffix = _split_name(child.value)
                for part in child.children:
                    if part.tag == "GIVN":
                        variant.given = part.value
                    elif part.tag == "SURN":
                        variant.surname = part.value
                    elif part.tag == "NPFX":
                        variant.prefix = part.value
                    elif part.tag == "NSFX":
                        variant.suffix = part.value
                    elif part.tag == "NICK":
                        variant.nickname = part.value
                    elif part.tag in PATRONYMIC_TAGS:
                        variant.patronymic = part.value
                    elif part.tag in ("TYPE", "LANG"):
                        variant.orig[part.tag.lower()] = part.value
                    else:
                        self.keep(variant, part, f"{where} NAME {tag}")
                variant.orig["variant"] = tag
                variants.append(variant)
            else:
                self.keep(name, child, f"{where} NAME")
        if spfx:
            name.orig["spfx"] = spfx
            if name.surname and not name.surname.startswith(spfx):
                name.surname = f"{spfx} {name.surname}"
        if name.patronymic is None:
            self._split_patronymic(name)
        elif name.given and name.given.endswith(" " + name.patronymic):
            name.given = name.given[: -len(name.patronymic) - 1].rstrip()
        name.note = self.cut(self.notes(notes), NOTE, "name note")
        name.citations = self.citations(cites, f"{where} NAME")
        self._clamp(name)
        for item in [*variants, *extra_names]:
            if item.given is None and item.orig.get("from") == "_MARNM":
                item.given = name.given
                item.patronymic = name.patronymic
            self._clamp(item)
        # Variants point back at their name by its index among the person's names.
        return [name, *variants, *extra_names]

    def _split_patronymic(self, name: NameRec) -> None:
        if not name.given:
            return
        words = name.given.split()
        if len(words) >= 2 and _is_cyrillic(words[-1]) and _PATRONYMIC.search(words[-1]):
            name.patronymic = words[-1]
            name.given = " ".join(words[:-1])
            name.orig["patr"] = "given"
            self.report.warn("patronymic_split", f"{name.given} {name.patronymic}")

    def _clamp(self, name: NameRec) -> None:
        for key, limit in (
            ("given", NAME_PART),
            ("patronymic", NAME_PART),
            ("surname", NAME_PART),
            ("nickname", NAME_PART),
            ("prefix", NAME_AFFIX),
            ("suffix", NAME_AFFIX),
        ):
            setattr(name, key, self.line(getattr(name, key), limit, f"name {key}"))

    # -- records -------------------------------------------------------------------

    def person(self, node: Node) -> PersonRec:
        person = PersonRec(xref=node.xref or "", line=node.line)
        where = node.xref or f"line {node.line}"
        notes: list[Node] = []
        cites: list[Node] = []
        objes: list[Node] = []
        assos: list[Node] = []
        for child in node.children:
            tag = child.tag
            if tag == "NAME":
                person.names.extend(self.name(child, where))
            elif tag == "SEX":
                sex = SEX.get((child.value or "").strip().upper())
                if sex is None:
                    self.keep(person, child, where)
                else:
                    person.sex = sex
                    if child.children:
                        person.orig["sex"] = raw(child)
            elif tag in ("NOTE", "SNOTE"):
                notes.append(child)
            elif tag == "SOUR":
                cites.append(child)
            elif tag == "OBJE":
                objes.append(child)
            elif tag == "FAMC":
                self._child_of(person, child, where)
            elif tag == "FAMS":
                if child.pointer and child.pointer in self.index:
                    person.partner_in.append(child.pointer)
                    if child.children:
                        person.orig.setdefault("fams", {})[child.pointer] = [
                            raw(c) for c in child.children
                        ]
                else:
                    self.report.warn("broken_pointer", f"{where}: FAMS {child.value}")
            elif tag == "ASSO" and child.pointer:
                assos.append(child)
            elif tag == "_LIVING" and (child.value or "").strip().upper() in ("Y", "N"):
                person.living = (child.value or "").strip().upper() == "Y"
            else:
                event = self.event(child, where, family=False)
                if event is not None:
                    person.events.append(event)
                else:
                    self.keep(person, child, where)
        if not person.names:
            person.names.append(NameRec(type="birth"))
            person.orig["no_name"] = True
        if len(person.names) > MAX_NAMES:
            self.report.warn("too_many_names", where)
            person.names = person.names[:MAX_NAMES]
        person.biography = self.cut(self.notes(notes, BIOGRAPHY), BIOGRAPHY, "biography")
        person.citations = self.citations(cites, where)
        person.media = self.media_refs(objes, where)
        for asso in assos:
            self._asso(person, asso, where)
        return person

    def _asso(self, person: PersonRec, node: Node, where: str) -> None:
        role_text = (node.text("RELA") or node.text("ROLE") or "").strip()
        if node.pointer not in self.index:
            self.report.warn("broken_pointer", f"{where}: ASSO {node.value}")
            return
        role = ROLES.get(role_text.upper())
        if role is None and _GODPARENT_WORDS.search(role_text):
            role = "godparent"
        baptism = next((event for event in person.events if event.type == "baptism"), None)
        if role == "godparent" and baptism is not None and node.pointer != person.xref:
            baptism.participants.append(Participant(node.pointer, "godparent"))
            rest = [c for c in node.children if c.tag not in ("RELA", "ROLE")]
            baptism.orig.setdefault("indi_asso", {})[node.pointer] = raw(node)
            if rest:
                self.report.tags["ASSO"] += 1
            return
        self.keep(person, node, where)

    def _child_of(self, person: PersonRec, node: Node, where: str) -> None:
        pointer = node.pointer
        if pointer is None or self.index.get(pointer) is None:
            self.report.warn("broken_pointer", f"{where}: FAMC {node.value}")
            return
        link = ChildOf(family_xref=pointer)
        cites = []
        for child in node.children:
            if child.tag == "PEDI":
                value = (child.value or "").strip().upper()
                relation = PEDIGREE.get(value)
                if value == "OTHER":
                    # 7.0: OTHER with the words in PHRASE (``Step``, ``Unknown``).
                    relation = PEDIGREE.get((child.text("PHRASE") or "").strip().upper(), "unknown")
                    link.orig["pedi_phrase"] = child.text("PHRASE")
                if relation is None:
                    self.keep(link, child, f"{where} FAMC")
                    relation = "unknown"
                link.relation1 = link.relation2 = relation
                if (child.value or "").strip().upper() not in ("BIRTH",):
                    link.orig["pedi"] = child.value
            elif child.tag in ("_FREL", "_MREL"):
                relation = PEDIGREE.get((child.value or "").strip().upper())
                if relation is None:
                    self.keep(link, child, f"{where} FAMC")
                    continue
                if child.tag == "_FREL":
                    link.relation1 = relation
                else:
                    link.relation2 = relation
                link.orig[child.tag.lower()] = child.value
            elif child.tag in ("SOUR", "_SOUR"):
                # 7.0 has no citation on FAMC: the export writes ``_SOUR``.
                cites.append(child)
            else:
                self.keep(link, child, f"{where} FAMC")
        link.citations = self.citations(cites, f"{where} FAMC")
        person.child_of.append(link)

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
        family.citations = self.citations(cites, where)
        family.media = self.media_refs(objes, where)
        return family

    def repository(self, node: Node) -> RepositoryRec:
        repo = RepositoryRec(xref=node.xref or "")
        where = node.xref or f"line {node.line}"
        notes = []
        for child in node.children:
            if child.tag == "NAME":
                repo.name = self.line(child.value, REPOSITORY_NAME, "repository") or ""
            elif child.tag == "ADDR":
                repo.address = self.cut(_address(child), ADDRESS, "address")
                if child.children:
                    repo.orig["addr"] = raw(child)
            elif child.tag in ("WWW", "_URL", "URL"):
                repo.url = self.line(child.value, URL, "url")
                repo.orig["url_tag"] = child.tag
            elif child.tag == "_ABBR" and child.value:
                repo.short_name = self.line(child.value, SHORT_NAME, "repository short name")
            elif child.tag in ("NOTE", "SNOTE"):
                notes.append(child)
            else:
                self.keep(repo, child, where)
        if not repo.name:
            repo.name = "Unnamed repository"
            repo.orig["no_name"] = True
        repo.note = self.cut(self.notes(notes), NOTE, "repository note")
        return repo

    def source(self, node: Node) -> SourceRec:
        source = SourceRec(xref=node.xref or "")
        where = node.xref or f"line {node.line}"
        notes = []
        objes = []
        for child in node.children:
            tag = child.tag
            if tag == "TITL":
                source.title = self.line(child.value, SHORT_TEXT, "source title") or ""
            elif tag == "ABBR" and not source.title:
                source.title = self.line(child.value, SHORT_TEXT, "source title") or ""
                source.orig["abbr_title"] = True
            elif tag == "AUTH":
                source.author = self.line(child.value, AUTHOR, "author")
            elif tag == "REPO" and child.pointer and source.repository_xref is None:
                if self.index.get(child.pointer) is None:
                    self.report.warn("broken_pointer", f"{where}: REPO {child.value}")
                    continue
                source.repository_xref = child.pointer
                for part in child.children:
                    if part.tag == "CALN" and source.call_number is None:
                        source.call_number = self.line(part.value, CALL_NUMBER, "call number")
                        medium = (part.text("MEDI") or "").strip().upper()
                        if medium in SOURCE_KINDS_BY_MEDIUM:
                            source.kind = SOURCE_KINDS_BY_MEDIUM[medium]
                        if part.children:
                            source.orig["caln"] = raw(part)
                    else:
                        source.orig.setdefault("repo_ext", []).append(raw(part))
            elif tag == "DATA":
                rest = []
                for data in child.children:
                    if (
                        data.tag == "EVEN"
                        and "data_even" not in source.orig
                        and (data.first("DATE") is not None or data.first("PLAC") is not None)
                    ):
                        if source.date is None:
                            source.date, _ = self.date(data.first("DATE"), f"{where} DATA")
                        source.place = self.place(data.first("PLAC"))
                        source.orig["data_even"] = raw(data)
                    else:
                        rest.append(data)
                if rest:
                    source.ext.append(
                        raw(Node(child.level, "DATA", child.value, None, child.line, rest))
                    )
            elif tag in ("DATE", "_DATE") and source.date is None:
                source.date, _ = self.date(child, where)
                source.orig["date_tag"] = True
            elif tag in ("WWW", "_URL", "URL", "_LINK"):
                source.url = self.line(child.value, URL, "url")
                source.orig["url_tag"] = tag
            elif tag in ("_TYPE", "_MEDI", "MEDI"):
                value = (child.value or "").strip()
                kind = SOURCE_KINDS_BY_MEDIUM.get(value.upper()) or (
                    value.lower() if value.lower() in SOURCE_KINDS else None
                )
                if kind is not None and not child.children:
                    source.kind = kind
                    source.orig["kind_tag"] = [tag, value]
                else:
                    self.keep(source, child, where)
            elif tag in ("NOTE", "SNOTE"):
                notes.append(child)
            elif tag == "OBJE":
                objes.append(child)
            else:
                self.keep(source, child, where)
        if not source.title:
            source.title = "Untitled source"
            source.orig["no_title"] = True
        source.note = self.cut(self.notes(notes), NOTE, "source note")
        source.media = self.media_refs(objes, where)
        return source

    def read_header(self, node: Node) -> None:
        header = self.header
        gedc = node.first("GEDC")
        header.gedcom_version = gedc.text("VERS") if gedc is not None else None
        sour = node.first("SOUR")
        if sour is not None:
            header.program = sour.value
            header.program_name = sour.text("NAME")
            header.program_version = sour.text("VERS")
        header.char = node.text("CHAR")
        header.language = node.text("LANG")
        plac = node.first("PLAC")
        if plac is not None and plac.text("FORM"):
            header.place_form = [part.strip() for part in plac.text("FORM").split(",")]  # type: ignore[union-attr]

    def run(self) -> Archive:
        records = self.parsed.records
        head = next((record for record in records if record.tag == "HEAD"), None)
        if head is not None:
            self.read_header(head)
        else:
            self.report.warn("no_header")
        people, families, sources, repositories, others = [], [], [], [], []
        for record in records:
            tag = record.tag
            if tag == "INDI":
                people.append(self.person(record))
            elif tag == "FAM":
                families.append(self.family(record))
            elif tag == "SOUR":
                sources.append(self.source(record))
            elif tag == "REPO":
                repositories.append(self.repository(record))
            elif tag == "OBJE":
                # Mapped when first pointed to; one nobody points to still counts.
                continue
            elif tag in _HANDLED_RECORDS:
                continue
            else:
                others.append(raw(record))
                self.report.tags[tag] += 1
        for record in records:
            if record.tag == "OBJE" and record.xref and record.xref not in self.media:
                items = self._media_from(record, record.xref)
                self.media[record.xref] = items[0] if items else None  # type: ignore[assignment]
                self.media_order.extend(items)
        _link_both_ways(people, families, self.report)
        return Archive(
            header=self.header,
            people=people,
            families=families,
            sources=sources,
            repositories=repositories,
            media=self.media_order,
            other_records=others,
            report=self.report,
        )


# Standard tags kept without a warning: identifiers and change records.
_QUIET_STANDARD = {
    "RIN", "RFN", "AFN", "REFN", "UID", "EXID", "CHAN", "CREA", "RESN", "LANG",
    "ADDR", "AGE", "AGNC", "PHON", "EMAIL", "FAX", "WWW", "SUBM", "ANCI", "DESI",
    "HUSB", "WIFE", "TYPE", "PHRASE", "RELI",
}  # fmt: skip


def _link_both_ways(people: list[PersonRec], families: list[FamilyRec], report: Report) -> None:
    """A family that lacks a child or partner its INDI names gets them (and
    the other way round), the way most programs read files from tools that
    wrote only one side."""

    by_xref = {family.xref: family for family in families}
    children = {family.xref: set(family.children) for family in families}
    sex = {person.xref: person.sex for person in people}
    by_person = {person.xref: person for person in people}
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
            link = next((l for l in person.child_of if l.family_xref == family.xref), None)
            if link is None:
                link = ChildOf(family_xref=family.xref)
                person.child_of.append(link)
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


def _split_name(value: str) -> tuple[str | None, str | None, str | None]:
    """``Given /Surname/ Suffix`` → its three parts."""

    value = " ".join(value.split())
    if "/" not in value:
        return value or None, None, None
    before, _, rest = value.partition("/")
    surname, _, after = rest.partition("/")
    before, after = before.strip(), after.strip()
    if not before and after:
        # Surname first (``/Kovács/ János``), as 5.5.1 allows: the rest is given.
        return after, surname.strip() or None, None
    return before or None, surname.strip() or None, after or None


def _strip_slashes(value: str) -> str:
    return value.replace("/", " ").strip()


def _is_cyrillic(word: str) -> bool:
    letters = [char for char in word if char.isalpha()]
    return bool(letters) and all("Ѐ" <= char <= "ӿ" for char in letters)


def _address(node: Node) -> str | None:
    lines = [node.value] if node.value else []
    parts = ("ADR1", "ADR2", "ADR3", "CITY", "STAE", "POST", "CTRY")
    for child in node.children:
        if child.tag in parts and child.value and child.value not in (node.value or ""):
            lines.append(child.value)
    return "\n".join(lines) or None


def _number(text: str | None) -> float | None:
    if text is None:
        return None
    try:
        value = float(text.strip())
    except ValueError:
        return None
    return value if value >= 0 and value < 1e9 else None


def _position(text: str | None) -> tuple[float, float, float, float] | None:
    """FTB's ``_POSITION x1 y1 x2 y2`` (pixels) as top, left, height, width."""

    if not text:
        return None
    parts = [_number(part) for part in text.replace(",", " ").split()]
    if len(parts) != 4 or any(part is None for part in parts):
        return None
    x1, y1, x2, y2 = parts  # type: ignore[misc]
    if x2 <= x1 or y2 <= y1:
        return None
    return (y1, x1, y2 - y1, x2 - x1)


def _coordinate(text: str | None, pattern: re.Pattern[str], negative: str, bound: float):
    if not text:
        return None
    match = pattern.match(text.strip())
    if match is None:
        return None
    value = float(match.group(2).replace(",", "."))
    hemisphere = (match.group(1) or match.group(3) or "").upper()
    if hemisphere == negative:
        value = -abs(value)
    if not -bound <= value <= bound:
        return None
    return value


def map_archive(parsed: Parsed) -> Archive:
    return _Mapper(parsed).run()


def living_guess(person: PersonRec, this_year: int) -> bool:
    """No death of any kind on record and no birth over 110 years ago."""

    if any(event.type in ("death", "burial", "cremation") for event in person.events):
        return False
    births = [event.date for event in person.events if event.type in ("birth", "baptism")]
    years = [value.start.year for value in births if value is not None and value.start]
    return not years or min(years) > this_year - 110


def single_conflicts(person: PersonRec) -> list[str]:
    """Once-in-a-life types with claims that cannot both be true."""

    found = []
    for event_type in SINGLE_EVENT_TYPES:
        # Two claims cannot both be true when one ends before another starts:
        # the latest start against the earliest end (linear, any count).
        lows, highs = [], []
        for event in person.events:
            if event.type == event_type and event.date and not event.date.phrase_only:
                low, high = dates.bounds(event.date)
                if low is not None:
                    lows.append(low)
                if high is not None:
                    highs.append(high)
        if lows and highs and max(lows) > min(highs):
            found.append(event_type)
    return found


def display_name(person: PersonRec) -> str:
    if not person.names:
        return person.xref
    name = person.names[0]
    text = names.full_name(name.given, name.patronymic, name.surname)
    return text or person.xref


__all__ = [
    "Archive",
    "CitationRec",
    "EventRec",
    "FamilyRec",
    "MediaRec",
    "MediaRef",
    "NameRec",
    "PersonRec",
    "PlaceRef",
    "Raw",
    "Report",
    "RepositoryRec",
    "SourceRec",
    "display_name",
    "living_guess",
    "map_archive",
    "raw",
    "single_conflicts",
]
