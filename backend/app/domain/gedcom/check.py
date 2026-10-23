"""GEDCOM 7.0 structure rules, from the specification's tag tables.

``check`` reads a 7.0 file the way a strict reader would and lists what
breaks the rules: a standard tag where the structure does not allow it, a
substructure too often or missing, an enumeration value outside its set, a
pointer to nothing or to the wrong kind of record, a date, coordinate or
crop that does not parse, ``CONC`` (gone in 7.0), a ``HEAD.SCHMA.TAG``
that is not an extension tag and its URI or documents a tag twice. Extension
tags (``_XYZ``) are allowed anywhere, with anything under them.

``allowed`` answers the writer's question: may this standard tag stand
under that structure?
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.domain import dates
from app.domain.gedcom.lines import LINE_BREAK, Node, parse

M = 10**9  # "any number"

# A structure: tag -> (min, max, the structure its lines follow).
Table = dict[str, tuple[int, int, str]]

_NOTES: Table = {"NOTE": (0, M, "NOTE"), "SNOTE": (0, M, "SNOTE_PTR")}
_CITES: Table = {"SOUR": (0, M, "CITATION")}
_OBJES: Table = {"OBJE": (0, M, "OBJE_LINK")}
_IDS: Table = {"REFN": (0, M, "REFN"), "UID": (0, M, "LEAF"), "EXID": (0, M, "EXID")}
_CHANGE: Table = {"CHAN": (0, 1, "CHAN"), "CREA": (0, 1, "CREA")}
_ADDRESS: Table = {
    "ADDR": (0, 1, "ADDR"),
    "PHON": (0, M, "LEAF"),
    "EMAIL": (0, M, "LEAF"),
    "FAX": (0, M, "LEAF"),
    "WWW": (0, M, "LEAF"),
}
_EVENT_DETAIL: Table = {
    "DATE": (0, 1, "DATE"),
    "PLAC": (0, 1, "PLAC"),
    **_ADDRESS,
    "AGNC": (0, 1, "LEAF"),
    "RELI": (0, 1, "LEAF"),
    "CAUS": (0, 1, "LEAF"),
    "RESN": (0, 1, "LEAF"),
    "SDATE": (0, 1, "DATE"),
    "ASSO": (0, M, "ASSO"),
    **_NOTES,
    **_CITES,
    **_OBJES,
    "UID": (0, M, "LEAF"),
}
_INDI_DETAIL: Table = {"AGE": (0, 1, "PHRASED"), **_EVENT_DETAIL}
_FAMILY_DETAIL: Table = {
    "HUSB": (0, 1, "SPOUSE_AGE"),
    "WIFE": (0, 1, "SPOUSE_AGE"),
    **_EVENT_DETAIL,
}
_NAME_PIECES: Table = {
    tag: (0, M, "LEAF") for tag in ("NPFX", "GIVN", "NICK", "SPFX", "SURN", "NSFX")
}

INDIVIDUAL_EVENTS = (
    "ADOP", "BAPM", "BARM", "BASM", "BIRT", "BLES", "BURI", "CENS", "CHR", "CHRA",
    "CONF", "CREM", "DEAT", "EMIG", "FCOM", "GRAD", "IMMI", "NATU", "ORDN", "PROB",
    "RETI", "WILL",
)  # fmt: skip
INDIVIDUAL_ATTRIBUTES = (
    "CAST", "DSCR", "EDUC", "IDNO", "NATI", "NCHI", "NMR", "OCCU", "PROP", "RELI",
    "RESI", "SSN", "TITL",
)  # fmt: skip
FAMILY_EVENTS = ("ANUL", "CENS", "DIV", "DIVF", "ENGA", "MARB", "MARC", "MARL", "MARR", "MARS")
FAMILY_ATTRIBUTES = ("NCHI", "RESI")

STRUCTURES: dict[str, Table] = {
    "FILE_ROOT": {
        "HEAD": (1, 1, "HEAD"),
        "INDI": (0, M, "INDI"),
        "FAM": (0, M, "FAM"),
        "OBJE": (0, M, "OBJE"),
        "REPO": (0, M, "REPO"),
        "SNOTE": (0, M, "SNOTE"),
        "SOUR": (0, M, "SOUR"),
        "SUBM": (0, M, "SUBM"),
        "TRLR": (1, 1, "LEAF"),
    },
    "HEAD": {
        "GEDC": (1, 1, "GEDC"),
        "SCHMA": (0, 1, "SCHMA"),
        "SOUR": (0, 1, "HEAD_SOUR"),
        "DEST": (0, 1, "LEAF"),
        "DATE": (0, 1, "HEAD_DATE"),
        "SUBM": (0, 1, "LEAF"),
        "COPR": (0, 1, "LEAF"),
        "LANG": (0, 1, "LEAF"),
        "PLAC": (0, 1, "HEAD_PLAC"),
        "NOTE": (0, 1, "NOTE"),
        "SNOTE": (0, 1, "SNOTE_PTR"),
    },
    "GEDC": {"VERS": (1, 1, "LEAF")},
    "SCHMA": {"TAG": (0, M, "LEAF")},
    "HEAD_SOUR": {
        "VERS": (0, 1, "LEAF"),
        "NAME": (0, 1, "LEAF"),
        "CORP": (0, 1, "CORP"),
        "DATA": (0, 1, "HEAD_SOUR_DATA"),
    },
    "CORP": dict(_ADDRESS),
    "HEAD_SOUR_DATA": {"DATE": (0, 1, "HEAD_DATE"), "COPR": (0, 1, "LEAF")},
    "HEAD_DATE": {"TIME": (0, 1, "LEAF")},
    "HEAD_PLAC": {"FORM": (1, 1, "LEAF")},
    "INDI": {
        "RESN": (0, 1, "LEAF"),
        "NAME": (0, M, "NAME"),
        "SEX": (0, 1, "LEAF"),
        **{tag: (0, M, "INDI_ATTR") for tag in INDIVIDUAL_ATTRIBUTES},
        "FACT": (0, M, "INDI_TYPED"),
        **{tag: (0, M, "INDI_EVENT") for tag in INDIVIDUAL_EVENTS},
        "BIRT": (0, M, "INDI_BIRTH"),
        "CHR": (0, M, "INDI_BIRTH"),
        "ADOP": (0, M, "INDI_ADOP"),
        "EVEN": (0, M, "INDI_TYPED"),
        "NO": (0, M, "NO"),
        **{tag: (0, M, "LDS") for tag in ("BAPL", "CONL", "ENDL", "INIL", "SLGC")},
        "FAMC": (0, M, "FAMC"),
        "FAMS": (0, M, "FAMS"),
        "SUBM": (0, M, "LEAF"),
        "ASSO": (0, M, "ASSO"),
        "ALIA": (0, M, "PHRASED"),
        "ANCI": (0, M, "LEAF"),
        "DESI": (0, M, "LEAF"),
        **_IDS,
        **_NOTES,
        **_CITES,
        **_OBJES,
        **_CHANGE,
    },
    "INDI_EVENT": {"TYPE": (0, 1, "LEAF"), **_INDI_DETAIL},
    "INDI_BIRTH": {"TYPE": (0, 1, "LEAF"), **_INDI_DETAIL, "FAMC": (0, 1, "LEAF")},
    "INDI_ADOP": {"TYPE": (0, 1, "LEAF"), **_INDI_DETAIL, "FAMC": (0, 1, "ADOP_FAMC")},
    "ADOP_FAMC": {"ADOP": (0, 1, "PHRASED")},
    "INDI_ATTR": {"TYPE": (0, 1, "LEAF"), **_INDI_DETAIL},
    "INDI_TYPED": {"TYPE": (1, 1, "LEAF"), **_INDI_DETAIL},
    "FAM": {
        "RESN": (0, 1, "LEAF"),
        **{tag: (0, M, "FAM_ATTR") for tag in FAMILY_ATTRIBUTES},
        "FACT": (0, M, "FAM_TYPED"),
        **{tag: (0, M, "FAM_EVENT") for tag in FAMILY_EVENTS},
        "EVEN": (0, M, "FAM_TYPED"),
        "NO": (0, M, "NO"),
        "HUSB": (0, 1, "PHRASED"),
        "WIFE": (0, 1, "PHRASED"),
        "CHIL": (0, M, "PHRASED"),
        "ASSO": (0, M, "ASSO"),
        "SUBM": (0, M, "LEAF"),
        "SLGS": (0, M, "LDS"),
        **_IDS,
        **_NOTES,
        **_CITES,
        **_OBJES,
        **_CHANGE,
    },
    "FAM_EVENT": {"TYPE": (0, 1, "LEAF"), **_FAMILY_DETAIL},
    "FAM_ATTR": {"TYPE": (0, 1, "LEAF"), **_FAMILY_DETAIL},
    "FAM_TYPED": {"TYPE": (1, 1, "LEAF"), **_FAMILY_DETAIL},
    "SPOUSE_AGE": {"AGE": (1, 1, "PHRASED")},
    "NO": {"DATE": (0, 1, "PHRASED"), **_NOTES, **_CITES},
    "LDS": {
        "DATE": (0, 1, "DATE"),
        "TEMP": (0, 1, "LEAF"),
        "PLAC": (0, 1, "PLAC"),
        "STAT": (0, 1, "LDS_STAT"),
        "FAMC": (0, 1, "LEAF"),
        **_NOTES,
        **_CITES,
    },
    "LDS_STAT": {"DATE": (1, 1, "HEAD_DATE")},
    "OBJE": {
        "RESN": (0, 1, "LEAF"),
        "FILE": (1, M, "FILE"),
        **_IDS,
        **_NOTES,
        **_CITES,
        **_CHANGE,
    },
    "FILE": {"FORM": (1, 1, "FORM"), "TITL": (0, 1, "LEAF"), "TRAN": (0, M, "FILE_TRAN")},
    "FORM": {"MEDI": (0, 1, "PHRASED")},
    "FILE_TRAN": {"FORM": (1, 1, "LEAF")},
    "REPO": {"NAME": (1, 1, "LEAF"), **_ADDRESS, **_NOTES, **_IDS, **_CHANGE},
    "SNOTE": {
        "MIME": (0, 1, "LEAF"),
        "LANG": (0, 1, "LEAF"),
        "TRAN": (0, M, "NOTE_TRAN"),
        **_CITES,
        **_IDS,
        **_CHANGE,
    },
    "SOUR": {
        "DATA": (0, 1, "SOUR_DATA"),
        "AUTH": (0, 1, "LEAF"),
        "TITL": (0, 1, "LEAF"),
        "ABBR": (0, 1, "LEAF"),
        "PUBL": (0, 1, "LEAF"),
        "TEXT": (0, 1, "TEXT"),
        "REPO": (0, M, "REPO_CITATION"),
        **_IDS,
        **_NOTES,
        **_OBJES,
        **_CHANGE,
    },
    "SOUR_DATA": {"EVEN": (0, M, "SOUR_EVEN"), "AGNC": (0, 1, "LEAF"), **_NOTES},
    "SOUR_EVEN": {"DATE": (0, 1, "PHRASED"), "PLAC": (0, 1, "PLAC")},
    "REPO_CITATION": {**_NOTES, "CALN": (0, M, "CALN")},
    "CALN": {"MEDI": (0, 1, "PHRASED")},
    "SUBM": {
        "NAME": (1, 1, "LEAF"),
        **_ADDRESS,
        **_OBJES,
        "LANG": (0, M, "LEAF"),
        **_IDS,
        **_NOTES,
        **_CHANGE,
    },
    "NAME": {
        "TYPE": (0, 1, "PHRASED"),
        **_NAME_PIECES,
        "TRAN": (0, M, "NAME_TRAN"),
        **_NOTES,
        **_CITES,
    },
    "NAME_TRAN": {"LANG": (1, 1, "LEAF"), **_NAME_PIECES},
    "PLAC": {
        "FORM": (0, 1, "LEAF"),
        "LANG": (0, 1, "LEAF"),
        "TRAN": (0, M, "PLAC_TRAN"),
        "MAP": (0, 1, "MAP"),
        "EXID": (0, M, "EXID"),
        **_NOTES,
    },
    "PLAC_TRAN": {"LANG": (1, 1, "LEAF")},
    "MAP": {"LATI": (1, 1, "LEAF"), "LONG": (1, 1, "LEAF")},
    "DATE": {"TIME": (0, 1, "LEAF"), "PHRASE": (0, 1, "LEAF")},
    "PHRASED": {"PHRASE": (0, 1, "LEAF")},
    "CITATION": {
        "PAGE": (0, 1, "LEAF"),
        "DATA": (0, 1, "CITATION_DATA"),
        "EVEN": (0, 1, "CITATION_EVEN"),
        "QUAY": (0, 1, "LEAF"),
        **_OBJES,
        **_NOTES,
    },
    "CITATION_DATA": {"DATE": (0, 1, "DATE"), "TEXT": (0, M, "TEXT")},
    "CITATION_EVEN": {"PHRASE": (0, 1, "LEAF"), "ROLE": (0, 1, "PHRASED")},
    "TEXT": {"MIME": (0, 1, "LEAF"), "LANG": (0, 1, "LEAF")},
    "OBJE_LINK": {"CROP": (0, 1, "CROP"), "TITL": (0, 1, "LEAF")},
    "CROP": {tag: (0, 1, "LEAF") for tag in ("TOP", "LEFT", "HEIGHT", "WIDTH")},
    "ASSO": {"PHRASE": (0, 1, "LEAF"), "ROLE": (1, 1, "PHRASED"), **_NOTES, **_CITES},
    "FAMC": {"PEDI": (0, 1, "PHRASED"), "STAT": (0, 1, "PHRASED"), **_NOTES},
    "FAMS": dict(_NOTES),
    "NOTE": {
        "MIME": (0, 1, "LEAF"),
        "LANG": (0, 1, "LEAF"),
        "TRAN": (0, M, "NOTE_TRAN"),
        **_CITES,
    },
    "NOTE_TRAN": {"MIME": (0, 1, "LEAF"), "LANG": (0, 1, "LEAF")},
    "SNOTE_PTR": {},
    "CHAN": {"DATE": (1, 1, "HEAD_DATE"), **_NOTES},
    "CREA": {"DATE": (1, 1, "HEAD_DATE")},
    "REFN": {"TYPE": (0, 1, "LEAF")},
    "EXID": {"TYPE": (0, 1, "LEAF")},
    "ADDR": {
        tag: (0, 1, "LEAF") for tag in ("ADR1", "ADR2", "ADR3", "CITY", "STAE", "POST", "CTRY")
    },
    "LEAF": {},
}

# Enumerations, by the structure and tag they stand in.
ENUMS: dict[tuple[str, str], set[str]] = {
    ("INDI", "SEX"): {"M", "F", "X", "U"},
    ("CITATION", "QUAY"): {"0", "1", "2", "3"},
    ("FAMC", "PEDI"): {"ADOPTED", "BIRTH", "FOSTER", "SEALING", "OTHER"},
    ("FAMC", "STAT"): {"CHALLENGED", "DISPROVEN", "PROVEN"},
    ("ASSO", "ROLE"): {
        "CHIL",
        "CLERGY",
        "FATH",
        "FRIEND",
        "GODP",
        "HUSB",
        "MOTH",
        "MULTIPLE",
        "NGHBR",
        "OFFICIATOR",
        "PARENT",
        "SPOU",
        "WIFE",
        "WITN",
        "OTHER",
    },
    ("NAME", "TYPE"): {"AKA", "BIRTH", "IMMIGRANT", "MAIDEN", "MARRIED", "PROFESSIONAL", "OTHER"},
    ("CALN", "MEDI"): {
        "AUDIO",
        "BOOK",
        "CARD",
        "ELECTRONIC",
        "FICHE",
        "FILM",
        "MAGAZINE",
        "MANUSCRIPT",
        "MAP",
        "NEWSPAPER",
        "PHOTO",
        "TOMBSTONE",
        "VIDEO",
        "OTHER",
    },
}
ENUMS[("FORM", "MEDI")] = ENUMS[("CALN", "MEDI")]
# Pointers and the record kind they must name.
POINTERS = {
    "FAMC": "FAM",
    "FAMS": "FAM",
    "HUSB": "INDI",
    "WIFE": "INDI",
    "CHIL": "INDI",
    "ASSO": "INDI",
    "ALIA": "INDI",
    "ANCI": "SUBM",
    "DESI": "SUBM",
    "SUBM": "SUBM",
    "SNOTE": "SNOTE",
    "REPO": "REPO",
    "OBJE": "OBJE",
}
_EVENTS_WITH_Y = set(INDIVIDUAL_EVENTS) | set(FAMILY_EVENTS)
_LATI = re.compile(r"^[NS]\d+(\.\d+)?$")
_LONG = re.compile(r"^[EW]\d+(\.\d+)?$")
_MIME = re.compile(r"^[A-Za-z0-9!#$&^_.+-]+/[A-Za-z0-9!#$&^_.+-]+$")
_TIME = re.compile(r"^\d{1,2}:\d{2}(:\d{2}(\.\d+)?)?Z?$")
_INTEGER = re.compile(r"^\d+$")
_EXTENSION_TAG = re.compile(r"^_[A-Z0-9_]+$")


def allowed(structure: str, tag: str) -> bool:
    return tag.startswith("_") or tag in STRUCTURES.get(structure, {})


def child_structure(structure: str, tag: str) -> str | None:
    found = STRUCTURES.get(structure, {}).get(tag)
    return found[2] if found else None


@dataclass(frozen=True)
class Problem:
    line: int
    path: str
    message: str

    def __str__(self) -> str:
        return f"line {self.line} {self.path}: {self.message}"


class _Checker:
    def __init__(self, records: list[Node]) -> None:
        self.records = records
        self.kinds: dict[str, str] = {}
        self.documented: set[str] = set()
        self.problems: list[Problem] = []

    def problem(self, node: Node, path: str, message: str) -> None:
        self.problems.append(Problem(node.line, path, message))

    def run(self) -> list[Problem]:
        root = Node(-1, "FILE_ROOT", children=self.records)
        if not self.records or self.records[0].tag != "HEAD":
            self.problem(root, "", "the file must start with HEAD")
        if not self.records or self.records[-1].tag != "TRLR":
            self.problem(root, "", "the file must end with TRLR")
        for record in self.records:
            if record.xref is not None:
                if record.xref in self.kinds:
                    self.problem(record, record.tag, f"xref {record.xref} used twice")
                self.kinds[record.xref] = record.tag
        head = self.records[0] if self.records else None
        gedc = head.first("GEDC") if head is not None else None
        if (
            gedc is None
            or (gedc.text("VERS") or "").strip() not in ("7.0", "7.0.0")
            and not ((gedc.text("VERS") or "").startswith("7.0."))
        ):
            self.problem(head or root, "HEAD", "GEDC.VERS must be 7.0")
        self.walk(root, "FILE_ROOT", "")
        return self.problems

    def walk(self, node: Node, structure: str, path: str) -> None:
        table = STRUCTURES[structure]
        counts: dict[str, int] = {}
        for child in node.children:
            here = f"{path}.{child.tag}" if path else child.tag
            if child.tag.startswith("_"):
                continue
            rule = table.get(child.tag)
            if rule is None:
                self.problem(child, here, f"{child.tag} is not allowed under {structure}")
                continue
            counts[child.tag] = counts.get(child.tag, 0) + 1
            self.payload(child, structure, here)
            self.walk(child, rule[2], here)
        for tag, (low, high, _next) in table.items():
            count = counts.get(tag, 0)
            if count < low:
                self.problem(node, path or "file", f"{tag} is required under {structure}")
            if count > high:
                self.problem(node, path or "file", f"{tag} at most {high}× under {structure}")

    def payload(self, node: Node, structure: str, path: str) -> None:
        tag, value = node.tag, node.value
        enum = ENUMS.get((structure, tag))
        if enum is not None and (value or "").strip() not in enum:
            self.problem(node, path, f"{value!r} is not one of {sorted(enum)}")
        pointed = POINTERS.get(tag)
        if STRUCTURES[structure][tag][2] == "SPOUSE_AGE":
            pointed = None  # a family event's HUSB / WIFE hold an AGE, not a pointer
        record_level = structure == "FILE_ROOT"
        if tag == "SOUR" and structure not in ("FILE_ROOT", "HEAD"):
            pointed = "SOUR"
        wrong = pointed is not None and self.kinds.get(value or "") != pointed
        if wrong and not record_level and value != "@VOID@":
            self.problem(node, path, f"{value!r} must point to a {pointed} record")
        if tag in ("DATE", "SDATE") and value and structure not in ("HEAD", "HEAD_SOUR_DATA"):
            try:
                dates.parse(value)
            except dates.DateError, ValueError:
                self.problem(node, path, f"date {value!r} does not parse")
        if tag == "LATI" and not _LATI.match(value or ""):
            self.problem(node, path, f"latitude {value!r}")
        if tag == "LONG" and not _LONG.match(value or ""):
            self.problem(node, path, f"longitude {value!r}")
        if tag == "FORM" and structure in ("FILE", "FILE_TRAN") and not _MIME.match(value or ""):
            self.problem(node, path, f"media type {value!r}")
        if tag == "TIME" and not _TIME.match(value or ""):
            self.problem(node, path, f"time {value!r}")
        if structure == "CROP" and not _INTEGER.match(value or ""):
            self.problem(node, path, f"crop {value!r} must be a whole number")
        if tag in _EVENTS_WITH_Y and structure in ("INDI", "FAM") and value not in (None, "Y"):
            self.problem(node, path, f"an event's value is Y or nothing, not {value!r}")
        if structure == "SCHMA" and tag == "TAG":
            parts = (value or "").split(" ")
            if len(parts) != 2 or not _EXTENSION_TAG.match(parts[0]) or ":" not in parts[1]:
                self.problem(node, path, f"{value!r} is not an extension tag and its URI")
            elif parts[0] in self.documented:
                self.problem(node, path, f"{parts[0]} is documented twice")
            else:
                self.documented.add(parts[0])
        if record_level and tag not in ("HEAD", "TRLR") and node.xref is None:
            self.problem(node, path, f"a {tag} record needs an xref")


def check(text: str) -> list[Problem]:
    """What breaks the GEDCOM 7.0 rules in ``text`` (empty: nothing)."""

    parsed = parse(text)
    problems = [
        Problem(number, "", f"line breaks the grammar: {start!r}")
        for number, start in parsed.bad_lines
    ]
    for number, row in enumerate(LINE_BREAK.split(text), start=1):
        parts = row.split(maxsplit=2)
        if len(parts) >= 2 and parts[1] == "CONC":
            problems.append(Problem(number, "", "CONC is not a structure in 7.0"))
    return problems + _Checker(parsed.records).run()


__all__ = ["ENUMS", "POINTERS", "STRUCTURES", "Problem", "allowed", "check", "child_structure"]
