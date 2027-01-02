"""The mapping's limits and tag tables, and the plain records a parsed file becomes."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from app.domain import dates
from app.domain.gedcom.lines import Node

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
# Goes by (Gramps' call name; German programs' Rufname) under NAME and its variants.
CALL_NAME_TAG = "_RUFNAME"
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


def joined_lines(*kept: Iterable[Raw]) -> list[Raw]:
    """The kept lines of records that become one: a line a record before has too (the same
    shared note's, for one) is not written again."""

    found: list[Raw] = []
    seen: set[str] = set()
    for lines in kept:
        keys = [(json.dumps(line, sort_keys=True), line) for line in lines]
        found += [line for key, line in keys if key not in seen]
        seen.update(key for key, _line in keys)
    return found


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


@dataclass(slots=True)
class Kept:
    """Raw lines kept on a record and the hints to write it back."""

    ext: Sequence[Raw] = field(default_factory=list)
    orig: dict = field(default_factory=dict)

    def data(self) -> dict | None:
        out = {}
        if self.ext:
            out["ext"] = self.ext
        if self.orig:
            out["orig"] = self.orig
        return out or None


@dataclass(slots=True)
class CitationRec(Kept):
    source_xref: str | None = None
    # A 5.5.1 inline source (``SOUR text``): its own new source.
    inline_title: str | None = None
    page: str | None = None
    quality: str | None = None
    excerpt: str | None = None
    note: str | None = None


@dataclass(slots=True)
class MediaRef(Kept):
    key: str = ""
    # The rectangle in pixels: top, left, height, width (GEDCOM 7 CROP).
    crop: tuple[float, float, float, float] | None = None
    primary: bool = False
    # Separate from the marked area: x, y, width, height in upright image fractions.
    portrait: tuple[float, float, float, float] | None = None


@dataclass(slots=True)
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


@dataclass(slots=True)
class PlaceRef:
    text: str
    # Jurisdictions from the smallest to the largest.
    parts: list[str]
    form: list[str] | None = None
    latitude: float | None = None
    longitude: float | None = None


@dataclass(slots=True)
class Participant:
    xref: str
    role: str


@dataclass(slots=True)
class EventRec(Kept):
    type: str = "custom"
    custom_type: str | None = None
    date: dates.GenealogicalDate | None = None
    date_text: str | None = None
    place: PlaceRef | None = None
    description: str | None = None
    note: str | None = None
    citations: Sequence[CitationRec] = field(default_factory=list)
    media: Sequence[MediaRef] = field(default_factory=list)
    participants: list[Participant] = field(default_factory=list)


@dataclass(slots=True)
class NameRec(Kept):
    type: str = "birth"
    given: str | None = None
    call_name: str | None = None
    patronymic: str | None = None
    surname: str | None = None
    prefix: str | None = None
    suffix: str | None = None
    nickname: str | None = None
    note: str | None = None
    citations: list[CitationRec] = field(default_factory=list)


@dataclass(slots=True)
class ChildOf(Kept):
    family_xref: str = ""
    relation1: str = "birth"
    relation2: str = "birth"
    citations: list[CitationRec] = field(default_factory=list)


@dataclass(slots=True)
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


@dataclass(slots=True)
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


@dataclass(slots=True)
class RepositoryRec(Kept):
    xref: str = ""
    name: str = ""
    short_name: str | None = None
    address: str | None = None
    url: str | None = None
    note: str | None = None


@dataclass(slots=True)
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


@dataclass(slots=True)
class Header:
    gedcom_version: str | None = None
    program: str | None = None
    program_name: str | None = None
    program_version: str | None = None
    char: str | None = None
    language: str | None = None
    place_form: list[str] | None = None


@dataclass(slots=True)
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


@dataclass(slots=True)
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
