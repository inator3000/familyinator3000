"""Build the public demo's seed (``scripts/demo/seed.json``) from Wikidata.

    python -m scripts.demo.build_seed [--cache DIR] [--refresh]

Two archives: Lesia Ukrainka's family, the Kosaches and the Drahomanovs
(Ukrainian, patronymics on), and the Roosevelts (English, patronymics off).
Who is in them and how their names are split into the app's parts (given
names, patronymic, surname, suffix, nickname, Goes by; birth, married and
pen names) is the ``CAST`` below; everything else comes from each person's
Wikidata item: sex, dates and places of birth, death and burial, parents,
spouses and the years of each marriage, the place items' names over time
(``P1448`` with its start and end), the jurisdictions they lay in over time
(``P131``), coordinates, the portrait's Commons file (``P18``), and the short
description. Every part of every name must appear in a name the item (or
its father's or a spouse's item) gives, so a name cannot drift from its
source. Wikidata's data is CC0; no Wikipedia text is used. Where P18 is not
a file the demo may show, ``PORTRAITS`` names a public-domain or CC0 Commons
file, chosen by hand, that ``scripts.demo_photos`` takes instead (the seed's
``portrait_overrides``).

Each item is read at a pinned revision: the ``wikidata`` map of the seed
already written (item → revision id), so a rebuild gives the same bytes.
``--refresh`` reads every item's latest revision instead and pins those.
Items are cached in ``--cache`` (``.cache/wikidata`` beside this file by
default; not committed). Wikidata is asked at most once a second, with a
User-Agent naming this project.

The rules the cast must keep: every person has a known date of death and
was born no later than 1920; nobody living is in the seed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import textwrap
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED_PATH = HERE / "seed.json"
CACHE_DIR = HERE / ".cache" / "wikidata"
USER_AGENT = (
    "familyinator3000-demo-seed/1.0 "
    "(https://gitea.misaka.ai/inator3000/familyinator3000; demo seed builder)"
)
ENTITY_URL = "https://www.wikidata.org/wiki/Special:EntityData/{q}.json"
ITEM_URL = "https://www.wikidata.org/wiki/{q}"
JULIAN = "http://www.wikidata.org/entity/Q1985786"
CIRCA = "Q5727902"
MALE, FEMALE = "Q6581097", "Q6581072"
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
# Jurisdictions held during these years are kept (the cast lived in them).
WINDOW = (1800, 1980)
# How far up a place's jurisdictions go: the place, what it lay in, and that.
PLACE_DEPTH = 1
LATEST_BIRTH_YEAR = 1920


@dataclass(frozen=True)
class N:
    """One name of a person, in the app's parts (``NameIn``)."""

    type: str = "birth"
    given: str | None = None
    surname: str | None = None
    patronymic: str | None = None
    suffix: str | None = None
    nickname: str | None = None
    call_name: str | None = None
    note: str | None = None

    def parts(self) -> list[str]:
        return [
            one
            for one in (
                self.given,
                self.surname,
                self.patronymic,
                self.suffix,
                self.nickname,
                self.call_name,
            )
            if one
        ]

    def body(self) -> dict:
        return {
            key: value
            for key, value in (
                ("type", self.type),
                ("given", self.given),
                ("call_name", self.call_name),
                ("patronymic", self.patronymic),
                ("surname", self.surname),
                ("suffix", self.suffix),
                ("nickname", self.nickname),
                ("note", self.note),
            )
            if value is not None
        }


@dataclass(frozen=True)
class Archive:
    key: str
    name: str
    # The language of its names and of the tree's relation words.
    lang: str
    # Place names in these languages, the first one's label as the fallback.
    place_langs: tuple[str, ...]
    patronymics: bool
    home: str
    cast: dict[str, tuple[N, ...]] = field(default_factory=dict)


PEN_UK = "Псевдонім"
PEN_EN = "Pen name"


def uk(given, patronymic, surname, type="birth", **extra) -> N:
    return N(type=type, given=given, patronymic=patronymic, surname=surname, **extra)


KOSACH = Archive(
    key="kosach",
    name="Косачі й Драгоманови",
    lang="uk",
    place_langs=("uk", "ru"),
    patronymics=True,
    home="Q298033",
    cast={
        # Petro Kosach and Olena Pchilka (Olha Drahomanova).
        "Q12113386": (uk("Петро", "Антонович", "Косач"),),
        "Q2447379": (
            uk("Ольга", "Петрівна", "Драгоманова"),
            uk("Ольга", "Петрівна", "Косач", "married"),
            N("also_known_as", given="Олена", surname="Пчілка", note=PEN_UK),
        ),
        # Their children, with the spouses Wikidata names.
        "Q12113385": (
            uk("Михайло", "Петрович", "Косач"),
            N("also_known_as", given="Михайло", surname="Обачний", note=PEN_UK),
        ),
        "Q298033": (
            uk("Лариса", "Петрівна", "Косач", nickname="Леся"),
            uk("Лариса", "Петрівна", "Косач-Квітка", "married"),
            N("also_known_as", given="Леся", surname="Українка", note=PEN_UK),
        ),
        "Q12113381": (
            uk("Ольга", "Петрівна", "Косач"),
            uk("Ольга", "Петрівна", "Косач-Кривинюк", "married"),
        ),
        "Q16702830": (uk("Микола", "Петрович", "Косач"),),
        "Q17330495": (
            uk("Оксана", "Петрівна", "Косач"),
            uk("Оксана", "Петрівна", "Косач-Шимановська", "married"),
        ),
        "Q12113380": (
            uk("Ізидора", "Петрівна", "Косач"),
            uk("Ізидора", "Петрівна", "Косач-Борисова", "married"),
        ),
        "Q3918002": (uk("Климент", "Васильович", "Квітка"),),
        "Q12097835": (
            uk("Олександра", "Євгенівна", "Судовщикова"),
            uk("Олександра", "Євгенівна", "Судовщикова-Косач", "married"),
            N("also_known_as", given="Грицько", surname="Григоренко", note=PEN_UK),
        ),
        "Q20070165": (uk("Євген", "Васильович", "Судовщиков"),),
        "Q12114664": (uk("Михайло", "Васильович", "Кривинюк"),),
        "Q65204705": (uk("Антон", "Борисович", "Шимановський"),),
        "Q65202543": (uk("Юрій", "Григорович", "Борисов"),),
        # Their grandchildren born by 1910.
        "Q65202685": (
            uk("Євгенія", "Михайлівна", "Косач"),
            uk("Євгенія", "Михайлівна", "Мільська", "married"),
        ),
        "Q11729548": (uk("Юрій", "Миколайович", "Косач"),),
        "Q65202409": (uk("Михайло", "Михайлович", "Кривинюк"),),
        # Petro Kosach's father, brother and sister.
        "Q65202652": (uk("Антон", "Григорович", "Косач"),),
        "Q12113382": (uk("Григорій", "Антонович", "Косач"),),
        "Q12113384": (
            uk("Олена", "Антонівна", "Косач"),
            uk("Олена", "Антонівна", "Тесленко-Приходько", "married"),
        ),
        "Q65204627": (uk("Петро", "Васильович", "Тесленко-Приходько"),),
        "Q65204629": (uk("Юрій", "Петрович", "Тесленко-Приходько"),),
        # The Drahomanovs: Olha's parents, uncle and brothers.
        "Q20729087": (uk("Петро", "Акимович", "Драгоманов"),),
        # Her surname at birth is not known: her married name comes first.
        "Q62479800": (uk("Єлизавета", "Іванівна", "Драгоманова", "married"),),
        "Q12102278": (uk("Яків", "Акимович", "Драгоманов"),),
        "Q62480177": (uk("Олександр", "Петрович", "Драгоманов"),),
        "Q12102280": (uk("Оксана", "Олександрівна", "Драгоманова"),),
        # Mykhailo Drahomanov's family.
        "Q1359722": (uk("Михайло", "Петрович", "Драгоманов"),),
        "Q20729010": (uk("Людмила", "Михайлівна", "Драгоманова", "married"),),
        "Q16698286": (uk("Світозар", "Михайлович", "Драгоманов"),),
        "Q22666170": (
            uk("Лідія", "Михайлівна", "Драгоманова"),
            uk("Лідія", "Михайлівна", "Шишманова", "married"),
        ),
        "Q2090694": (uk("Іван", "Димитров", "Шишманов"),),
        "Q3658236": (N(given="Дмитро", surname="Шишманов"),),
        "Q63064737": (
            uk("Аріадна", "Михайлівна", "Драгоманова"),
            uk("Аріадна", "Михайлівна", "Труш", "married"),
        ),
        "Q1364775": (uk("Іван", "Іванович", "Труш"),),
        "Q65202752": (
            uk("Аріадна", "Іванівна", "Труш"),
            uk("Аріадна", "Іванівна", "Слоневська", "married"),
        ),
        "Q20070352": (uk("Мирон", "Іванович", "Труш"),),
        "Q20070353": (uk("Роман", "Іванович", "Труш"),),
    },
)


def en(given, surname, type="birth", **extra) -> N:
    return N(type=type, given=given, surname=surname, **extra)


ROOSEVELT = Archive(
    key="roosevelt",
    name="Roosevelt family",
    lang="en",
    place_langs=("en",),
    patronymics=False,
    home="Q83396",
    cast={
        # Theodore Roosevelt Sr. and Martha Bulloch, and their children.
        "Q3564517": (en("Theodore", "Roosevelt", suffix="Sr."),),
        "Q6774355": (
            en("Martha Stewart", "Bulloch", nickname="Mittie"),
            en("Martha", "Roosevelt", "married"),
        ),
        "Q4853497": (
            en("Anna", "Roosevelt", nickname="Bamie"),
            en("Anna", "Cowles", "married"),
        ),
        "Q8017920": (en("William Sheffield", "Cowles"),),
        "Q33866": (en("Theodore", "Roosevelt", nickname="Teddy"),),
        "Q5365719": (en("Elliott Bulloch", "Roosevelt", call_name="Elliott"),),
        "Q5170600": (
            en("Corinne", "Roosevelt"),
            en("Corinne", "Robinson", "married"),
        ),
        "Q27927426": (en("Douglas", "Robinson", suffix="Jr."),),
        # Theodore's wives and children.
        "Q2836599": (
            en("Alice Hathaway", "Lee", call_name="Alice"),
            en("Alice Hathaway", "Roosevelt", "married", call_name="Alice"),
        ),
        "Q237590": (
            en("Edith Kermit", "Carow", call_name="Edith"),
            en("Edith Kermit", "Roosevelt", "married", call_name="Edith"),
        ),
        "Q2836665": (
            en("Alice Lee", "Roosevelt", call_name="Alice"),
            en("Alice", "Longworth", "married"),
        ),
        "Q465874": (en("Nicholas", "Longworth", suffix="III"),),
        "Q449894": (en("Theodore", "Roosevelt", suffix="Jr.", nickname="Ted"),),
        "Q5354235": (
            en("Eleanor Butler", "Alexander", call_name="Eleanor"),
            en("Eleanor Butler", "Roosevelt", "married", call_name="Eleanor"),
        ),
        "Q7781999": (en("Theodore", "Roosevelt", suffix="III"),),
        "Q330431": (en("Kermit", "Roosevelt"),),
        "Q5403210": (
            en("Ethel Carow", "Roosevelt", call_name="Ethel"),
            en("Ethel", "Derby", "married"),
        ),
        "Q4786498": (
            en("Archibald Bulloch", "Roosevelt", call_name="Archibald", nickname="Archie"),
        ),
        "Q4889668": (en("Quentin", "Roosevelt"),),
        # Elliott's wife and children: Anna Eleanor goes by Eleanor.
        "Q4767063": (
            en("Anna Rebecca", "Hall", call_name="Anna"),
            en("Anna Rebecca", "Roosevelt", "married", call_name="Anna"),
        ),
        "Q83396": (en("Anna Eleanor", "Roosevelt", call_name="Eleanor"),),
        "Q116439512": (en("Elliott Bulloch", "Roosevelt", suffix="Jr.", call_name="Elliott"),),
        "Q5642630": (en("Gracie Hall", "Roosevelt", call_name="Hall"),),
        # James Roosevelt, his two wives and two sons.
        "Q2616627": (en("James", "Roosevelt", suffix="Sr."),),
        "Q75766481": (
            en("Rebecca Brien", "Howland", call_name="Rebecca"),
            en("Rebecca", "Roosevelt", "married"),
        ),
        "Q6142411": (en("James Roosevelt", "Roosevelt", call_name="James", nickname="Rosy"),),
        "Q4994309": (
            en("Sara Ann", "Delano", call_name="Sara"),
            en("Sara Ann", "Roosevelt", "married", call_name="Sara"),
        ),
        "Q8007": (en("Franklin Delano", "Roosevelt", call_name="Franklin"),),
        # Franklin and Eleanor's children.
        "Q4767446": (en("Anna Eleanor", "Roosevelt", call_name="Anna"),),
        "Q359797": (en("James", "Roosevelt", suffix="II"),),
        "Q75766447": (en("Franklin Delano", "Roosevelt", call_name="Franklin"),),
        "Q3889699": (en("Elliott", "Roosevelt"),),
        "Q275876": (en("Franklin Delano", "Roosevelt", suffix="Jr.", call_name="Franklin"),),
        "Q6219636": (en("John Aspinwall", "Roosevelt", call_name="John"),),
    },
)

# The first becomes the demo account's own archive: the one a visitor's sign-in opens.
ARCHIVES = (ROOSEVELT, KOSACH)


@dataclass(frozen=True)
class Portrait:
    """A Commons file chosen by hand as a person's portrait instead of their
    item's ``P18``."""

    file: str
    # The licence template on the file's Commons page when it was chosen.
    licence: str
    why: str


# Reviewed by hand on 2026-12-08. These people's P18 files are CC BY 2.0,
# which scripts.demo_photos refuses, so they had no portrait. Each file is a
# portrait of the person alone, public domain or CC0 on its Commons page.
# The seed lists them as ``portrait_overrides``. scripts.demo_photos takes
# them before P18 and still checks each file's licence with Commons, like any
# other file.
PORTRAITS = {
    "Q8007": Portrait(
        "Franklin D. Roosevelt - NARA - 535943.jpg",
        "PD-USGov-Treasury",
        "his portrait as president (1942-1945), a US federal work: the Office of War "
        "Information's Photographs of Notable Personalities, National Archives 535943 "
        "(208-PU-171G(1A)); P18 is the CC BY 2.0 FDR 1944 Color Portrait",
    ),
    "Q83396": Portrait(
        "Eleanor Roosevelt portrait 1933.jpg",
        "PD-US-not renewed",
        "head-and-shoulders portrait, 20 July 1933, Library of Congress cph.3c08091, "
        "copyright not renewed; P18 is the CC BY 2.0 photograph at the United Nations",
    ),
    "Q4994309": Portrait(
        "Portrait photograph of Mrs. James Roosevelt.jpg",
        "Cc-zero",
        "Arnold Genthe's portrait, 12 February 1937, Library of Congress agc.7a10269, "
        "cropped to the picture (the same photograph as PD-US-no notice: "
        "Portrait photograph of Mrs. James Roosevelt LOC agc.7a10269.jpg, "
        "which keeps the slide's black frame); "
        "Sara Delano (1854-1941) portrait.jpg was passed over because it has been "
        "through an AI upscaler; P18 is the CC BY 2.0 photograph of July 1932",
    ),
}

# Properties a citation names (the page of the item it cites).
PROPERTY = {
    "P569": "date of birth",
    "P19": "place of birth",
    "P570": "date of death",
    "P20": "place of death",
    "P119": "place of burial",
    "P4602": "date of burial",
    "P26": "spouse",
    "P22": "father",
    "P25": "mother",
}
NAME_PROPERTIES = ("P1477", "P2562", "P742", "P1449", "P1559", "P2561")


class SeedError(RuntimeError):
    """The cast and Wikidata disagree: the seed is not written."""


class Wikidata:
    """Items read at pinned revisions, cached, at most one request a second."""

    def __init__(self, cache: Path, pinned: dict[str, int], refresh: bool) -> None:
        self.cache = cache
        self.pinned = pinned
        self.refresh = refresh
        self.read: dict[str, int] = {}
        self._items: dict[str, dict] = {}
        self._last = 0.0

    def item(self, q: str) -> dict:
        if q in self._items:
            return self._items[q]
        revision = None if self.refresh else self.pinned.get(q)
        if revision is not None:
            path = self.cache / f"{q}-{revision}.json"
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(self._get(ENTITY_URL.format(q=q) + f"?revision={revision}"))
            raw = path.read_bytes()
        else:
            raw = self._get(ENTITY_URL.format(q=q))
        entities = json.loads(raw)["entities"]
        item = entities.get(q) or next(iter(entities.values()))
        if item.get("id") != q:
            raise SeedError(f"{q} is now {item.get('id')} (merged on Wikidata): update the cast")
        if revision is None:
            self.cache.mkdir(parents=True, exist_ok=True)
            (self.cache / f"{q}-{item['lastrevid']}.json").write_bytes(raw)
        self.read[q] = int(item["lastrevid"])
        self._items[q] = item
        return item

    def _get(self, url: str) -> bytes:
        wait = 1.0 - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        finally:
            self._last = time.monotonic()


def statements(item: dict, prop: str) -> list[dict]:
    """The property's statements, best rank first, deprecated ones left out."""

    found = [one for one in item.get("claims", {}).get(prop, []) if one.get("rank") != "deprecated"]
    preferred = [one for one in found if one.get("rank") == "preferred"]
    return preferred + [one for one in found if one.get("rank") != "preferred"]


def value(statement: dict):
    return statement["mainsnak"].get("datavalue", {}).get("value")


def ids(item: dict, prop: str) -> list[str]:
    return [
        v["id"] for one in statements(item, prop) if isinstance(v := value(one), dict) and "id" in v
    ]


def first_id(item: dict, prop: str) -> str | None:
    found = ids(item, prop)
    return found[0] if found else None


def year_of(time_value: dict) -> int:
    return int(time_value["time"][1:].split("-")[0]) * (-1 if time_value["time"][0] == "-" else 1)


def _qualifier_time(statement: dict, prop: str) -> dict | None:
    for one in statement.get("qualifiers", {}).get(prop, []):
        found = one.get("datavalue", {}).get("value")
        if isinstance(found, dict) and "time" in found:
            return found
    return None


def date_text(time_value: dict, statement: dict | None = None) -> str | None:
    """A Wikidata time as the app's GEDCOM date text; None below a year's precision."""

    precision = time_value["precision"]
    if precision < 9:
        return None
    year, month, day = (int(part) for part in time_value["time"][1:11].split("-"))
    if precision >= 11 and day:
        text = f"{day} {MONTHS[month - 1]} {year}"
    elif precision >= 10 and month:
        text = f"{MONTHS[month - 1]} {year}"
    else:
        text = str(year)
    if time_value.get("calendarmodel") == JULIAN and precision >= 10:
        text = f"@#DJULIAN@ {text}"
    if statement is not None:
        earliest = _qualifier_time(statement, "P1319")
        latest = _qualifier_time(statement, "P1326")
        if earliest and latest:
            return f"BET {year_of(earliest)} AND {year_of(latest)}"
        circa = [
            one.get("datavalue", {}).get("value", {}).get("id")
            for one in statement.get("qualifiers", {}).get("P1480", [])
        ]
        if CIRCA in circa:
            return f"ABT {text}"
    return text


def best_date(item: dict, prop: str) -> str | None:
    """The best-ranked date with the finest precision; of a day written in
    both calendars, the Julian one (the record's own)."""

    candidates = [
        (one, v)
        for one in statements(item, prop)
        if isinstance(v := value(one), dict) and "time" in v
    ]
    if not candidates:
        return None
    rank = candidates[0][0].get("rank")
    same_rank = [pair for pair in candidates if pair[0].get("rank") == rank]
    finest = max(v["precision"] for _one, v in same_rank)
    finest_ones = [pair for pair in same_rank if pair[1]["precision"] == finest]
    julian = [pair for pair in finest_ones if pair[1].get("calendarmodel") == JULIAN]
    one, v = (julian or finest_ones)[0]
    return date_text(v, one)


def valid_text(statement: dict) -> str | None:
    start = _qualifier_time(statement, "P580")
    end = _qualifier_time(statement, "P582")
    if start and end:
        return f"FROM {year_of(start)} TO {year_of(end)}"
    if start:
        return f"FROM {year_of(start)}"
    if end:
        return f"TO {year_of(end)}"
    return None


def label(item: dict, langs: tuple[str, ...]) -> str:
    labels = item.get("labels", {})
    for lang in (*langs, "en", "uk", "ru"):
        if lang in labels:
            return labels[lang]["value"]
    raise SeedError(f"{item['id']} has no label in {', '.join(langs)} or English")


_WORD = re.compile(r"[\w'’‘ʼ-]+")


def name_words(item: dict) -> set[str]:
    """Every word of every name Wikidata gives the item, in any language."""

    texts = [one["value"] for one in item.get("labels", {}).values()]
    texts += [one["value"] for many in item.get("aliases", {}).values() for one in many]
    for prop in NAME_PROPERTIES:
        for one in statements(item, prop):
            found = value(one)
            texts.append(found.get("text", "") if isinstance(found, dict) else str(found or ""))
    words = set()
    for text in texts:
        for word in _WORD.findall(text):
            words.add(word.casefold())
            words.update(part.casefold() for part in word.split("-"))
    return words


def check_name(q: str, name: N, words: set[str], father: str | None = None) -> None:
    """Every word of the name is in a name Wikidata gives; a patronymic may
    instead come from the father's given name (``father``) in the cast."""

    if father and name.patronymic and name.patronymic[:4] == father[:4]:
        words = words | {name.patronymic.casefold()}
    for part in name.parts():
        for word in part.split():
            word = word.rstrip(".").casefold()
            # A woman's surname may be given in its man's form (Драгоманова, Драгоманов).
            if word in words or (len(word) > 3 and word[:-1] in words):
                continue
            raise SeedError(f"{q}: «{word}» of {name.body()} is in no name Wikidata gives")


@dataclass
class _Places:
    wd: Wikidata
    archive: Archive
    found: dict[str, dict] = field(default_factory=dict)

    def add(self, q: str, depth: int = 0) -> str:
        if q in self.found:
            return q
        item = self.wd.item(q)
        self.found[q] = {}  # a cycle stops here
        names = []
        for one in statements(item, "P1448"):
            text = value(one)
            if isinstance(text, dict) and text.get("language") in self.archive.place_langs:
                names.append(
                    {"name": text["text"], "lang": text["language"], "valid": valid_text(one)}
                )
        # The name of today first: of two valid on a day the first listed wins.
        # Then the older ones, the latest first, each language after the archive's.
        names.sort(
            key=lambda one: (
                one["valid"] is not None and "TO" in one["valid"],
                one["lang"] != self.archive.lang,
                -int(one["valid"].rsplit("TO ", 1)[1])
                if one["valid"] and "TO" in one["valid"]
                else 0,
            )
        )
        if not any(one["lang"] == self.archive.lang for one in names):
            names.insert(
                0,
                {
                    "name": label(item, self.archive.place_langs),
                    "lang": self.archive.lang,
                    "valid": None,
                },
            )
        unique = []
        for one in names:
            if one not in unique:
                unique.append({key: val for key, val in one.items() if val is not None})
        parents = []
        if depth < PLACE_DEPTH:
            for one in statements(item, "P131"):
                parent = value(one)
                if not isinstance(parent, dict) or "id" not in parent or parent["id"] == q:
                    continue
                start = _qualifier_time(one, "P580")
                end = _qualifier_time(one, "P582")
                if (start and year_of(start) > WINDOW[1]) or (end and year_of(end) < WINDOW[0]):
                    continue
                if parent["id"] in self.found and not self.found[parent["id"]]:
                    continue  # its own ancestor: no cycles
                self.add(parent["id"], depth + 1)
                entry = {"parent": parent["id"], "valid": valid_text(one)}
                parents.append({key: val for key, val in entry.items() if val is not None})
        coordinates = next(
            (v for one in statements(item, "P625") if isinstance(v := value(one), dict)), None
        )
        place = {
            "key": q,
            "type": place_type(item, depth),
            "names": unique,
            "parents": parents,
            "note": f"Wikidata {q}",
        }
        if coordinates:
            place["latitude"] = round(coordinates["latitude"], 5)
            place["longitude"] = round(coordinates["longitude"], 5)
        self.found[q] = place
        return q


COUNTRY_CLASSES = {"Q6256", "Q3624078", "Q3024240", "Q48349", "Q417175", "Q15634554"}
CEMETERY_CLASSES = {"Q39614"}
_SETTLEMENT = re.compile(
    r"\b(city|town|village|capital|human settlement|neighbou?rhood|hamlet|commune)\b",
    re.IGNORECASE,
)
_REGION = re.compile(
    r"governorate|oblast|province|state\b|republic|region|kingdom|empire|voivodeship|crown land"
    r"|duchy|department|canton",
    re.IGNORECASE,
)
_DISTRICT = re.compile(
    r"uyezd|uezd|raion|county|district|powiat|okruha|hromada|municipality|township|borough|volost",
    re.IGNORECASE,
)


_CEMETERY = re.compile(r"cemetery|churchyard|graveyard|tomb|necropolis", re.IGNORECASE)
_BUILDING = re.compile(
    r"\b(house|museum|hospital|hotel|estate|historic site|mansion|sanatorium|clinic)\b",
    re.IGNORECASE,
)


def place_type(item: dict, depth: int) -> str:
    """The app's place type from the item's classes and English label and
    description; what none of them tells is a settlement where something
    happened and a region above it."""

    classes = set(ids(item, "P31"))
    english = item.get("labels", {}).get("en", {}).get("value", "")
    description = item.get("descriptions", {}).get("en", {}).get("value", "")
    head = description.split(" of ")[0].split(" in ")[0].strip()
    if classes & CEMETERY_CLASSES or _CEMETERY.search(english):
        return "cemetery"
    if classes & COUNTRY_CLASSES:
        return "country"
    if _REGION.search(english):
        return "region"
    if _DISTRICT.search(english):
        return "district"
    if _BUILDING.search(english) or _BUILDING.search(head):
        return "building"
    if _SETTLEMENT.search(head):
        return "settlement"
    if _REGION.search(head):
        return "region"
    if _DISTRICT.search(head):
        return "district"
    return "settlement" if depth == 0 else "region"


def _cite(q: str, *props: str) -> dict:
    return {"person": q, "page": "; ".join(f"{p} {PROPERTY[p]}" for p in props)}


def build_archive(wd: Wikidata, archive: Archive) -> dict:
    places = _Places(wd, archive)
    people = []
    items = {q: wd.item(q) for q in archive.cast}
    for q, names in archive.cast.items():
        item = items[q]
        death = best_date(item, "P570")
        birth = best_date(item, "P569")
        if death is None:
            raise SeedError(f"{q}: no date of death on Wikidata; the demo holds the dead only")
        born = [year_of(v) for one in statements(item, "P569") if isinstance(v := value(one), dict)]
        if not born or min(born) > LATEST_BIRTH_YEAR:
            raise SeedError(f"{q}: born after {LATEST_BIRTH_YEAR} or not known to be born by then")
        words = name_words(item)
        for related in ids(item, "P22") + ids(item, "P26"):
            if related in archive.cast:
                words |= name_words(items[related])
        father = next((p for p in ids(item, "P22") if p in archive.cast), None)
        father_given = archive.cast[father][0].given if father else None
        for name in names:
            check_name(q, name, words, father_given)
        sex = {MALE: "male", FEMALE: "female"}.get(first_id(item, "P21") or "", "unknown")
        events = []
        for kind, date_prop, place_prop in (
            ("birth", "P569", "P19"),
            ("death", "P570", "P20"),
            ("burial", "P4602", "P119"),
        ):
            date = best_date(item, date_prop) if date_prop != "P569" else birth
            place = first_id(item, place_prop)
            if date is None and place is None:
                continue
            props = [p for p, there in ((date_prop, date), (place_prop, place)) if there]
            event = {"type": kind, "citations": [_cite(q, *props)]}
            if date:
                event["date"] = date
            if place:
                event["place"] = places.add(place)
            events.append(event)
        image = next(
            (v for one in statements(item, "P18") if isinstance(v := value(one), str)), None
        )
        person = {
            "key": q,
            "sex": sex,
            "names": [name.body() for name in names],
            "events": events,
            "source": {
                "title": f"Wikidata: {label(item, (archive.lang,))} ({q})",
                "item": q,
            },
        }
        description = item.get("descriptions", {}).get(archive.lang, {}).get("value")
        if description:
            person["biography"] = description
        if image:
            person["image"] = image
        people.append(person)
    return {
        "key": archive.key,
        "name": archive.name,
        "lang": archive.lang,
        "patronymics": archive.patronymics,
        "home": archive.home,
        "people": people,
        "families": families(archive, items),
        "places": [places.found[q] for q in sorted(places.found)],
    }


def families(archive: Archive, items: dict[str, dict]) -> list[dict]:
    """The couples (``P26`` both ways, and every child's two parents) and
    their children in birth order; a child with one parent in the cast is in
    a family of that parent alone."""

    couples: dict[tuple[str | None, str | None], dict] = {}

    def couple(one: str | None, other: str | None) -> dict:
        partners = sorted(
            (p for p in (one, other) if p), key=lambda p: (first_id(items[p], "P21") != MALE, p)
        )
        key = (partners[0] if partners else None, partners[1] if len(partners) > 1 else None)
        return couples.setdefault(
            key, {"partners": [p for p in key if p], "children": [], "events": [], "citations": []}
        )

    for q, item in items.items():
        for spouse_statement in statements(item, "P26"):
            spouse = value(spouse_statement)
            if not isinstance(spouse, dict) or spouse.get("id") not in archive.cast:
                continue
            family = couple(q, spouse["id"])
            family["kind"] = "married"
            if (
                not any(c["page"].startswith("P26") for c in family["citations"])
                and q == family["partners"][0]
            ):
                family["citations"].append(_cite(q, "P26"))
            start = _qualifier_time(spouse_statement, "P580")
            if start and not family["events"]:
                marriage = {
                    "type": "marriage",
                    "date": date_text(start),
                    "citations": [_cite(q, "P26")],
                }
                family["events"].append(marriage)
    for q, item in items.items():
        father = next((p for p in ids(item, "P22") if p in archive.cast), None)
        mother = next((p for p in ids(item, "P25") if p in archive.cast), None)
        if father is None and mother is None:
            continue
        family = couple(father, mother)
        family["children"].append(q)
    out = []
    for family in couples.values():
        family["children"].sort(key=lambda q: (_sort_birth(items[q]), q))
        family.setdefault("kind", "married" if len(family["partners"]) == 2 else "unknown")
        if not family["citations"]:
            family.pop("citations")
        out.append(family)
    for family in out:
        for partner in family["partners"]:
            if partner not in archive.cast:
                raise SeedError(f"{partner} is in a family but not in the cast")
    return sorted(out, key=lambda f: (f["partners"], f["children"]))


def _sort_birth(item: dict) -> str:
    for one in statements(item, "P569"):
        found = value(one)
        if isinstance(found, dict) and "time" in found:
            return found["time"]
    return "+9999"


def build(wd: Wikidata) -> dict:
    archives = [build_archive(wd, archive) for archive in ARCHIVES]
    cast = {q for archive in ARCHIVES for q in archive.cast}
    for q in PORTRAITS:
        if q not in cast:
            raise SeedError(f"{q} has a portrait chosen but is not in the cast")
    return {
        "about": (
            "The public demo's seed, built by scripts/demo/build_seed.py from Wikidata "
            "(CC0 1.0); see scripts/demo/NOTICE."
        ),
        "archives": archives,
        "portrait_overrides": {q: one.file for q, one in sorted(PORTRAITS.items())},
        "wikidata": dict(sorted(wd.read.items(), key=lambda pair: int(pair[0][1:]))),
    }


NOTICE_PATH = HERE / "NOTICE"
NOTICE_HEAD = """The public demo's seed (seed.json)
==================================

Source: Wikidata, https://www.wikidata.org/ - its structured data is
available under the Creative Commons CC0 1.0 Universal Public Domain
Dedication (https://creativecommons.org/publicdomain/zero/1.0/). No credit is
required; the demo gives it anyway (GET /api/demo `credits`).

What is taken: names (labels, aliases, birth, married and pen names), sex,
dates and places of birth, death and burial, parents, spouses and the years
of marriages, the short description, the portrait's Commons file name; and of
each place its names over time, the jurisdictions it lay in, its coordinates
and its class. Nothing is taken from Wikipedia. scripts/demo/build_seed.py
says how each part of a name was checked against the item.

The portraits are not in this repository: scripts.demo_photos fetches them
from Wikimedia Commons on the demo's host, public-domain and CC0 files only,
each credited with its author, source page and licence.

Portraits chosen by hand (seed.json `portrait_overrides`, build_seed.py
`PORTRAITS`): for these people scripts.demo_photos takes the Commons file
below instead of their item's P18 (which is CC BY 2.0), and checks its
licence with Commons like any other file. Licence template as on the file's
page when it was chosen:

{portraits}

Every Wikidata item read, at the revision the seed was built from
(https://www.wikidata.org/w/index.php?oldid=<revision>):

"""


def notice(seed: dict) -> str:
    names = {}
    for archive in seed["archives"]:
        for person in archive["people"]:
            names[person["key"]] = (
                person["source"]["title"].removeprefix("Wikidata: ").rsplit(" (", 1)[0]
            )
        for place in archive["places"]:
            names.setdefault(place["key"], place["names"][0]["name"])
    lines = [
        f"{q:<11} {revision:>11}  {names.get(q, '')}".rstrip()
        for q, revision in seed["wikidata"].items()
    ]
    portraits = "\n\n".join(
        textwrap.fill(
            f"{q} {names.get(q, '')}: {one.file} ({one.licence}): {one.why}.",
            width=78,
            subsequent_indent="  ",
            break_long_words=False,
            break_on_hyphens=False,
        )
        for q, one in sorted(PORTRAITS.items())
    )
    return NOTICE_HEAD.format(portraits=portraits) + "\n".join(lines) + "\n"


def dumps(seed: dict) -> str:
    return json.dumps(seed, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--cache", type=Path, default=CACHE_DIR)
    parser.add_argument("--refresh", action="store_true", help="read every item's latest revision")
    parser.add_argument("--out", type=Path, default=SEED_PATH)
    args = parser.parse_args(argv)
    pinned = {}
    if args.out.exists():
        pinned = {
            q: int(rev) for q, rev in json.loads(args.out.read_text("utf-8"))["wikidata"].items()
        }
    try:
        seed = build(Wikidata(args.cache, pinned, args.refresh))
    except SeedError as error:
        print(f"build_seed: {error}", file=sys.stderr)
        return 1
    args.out.write_text(dumps(seed), encoding="utf-8")
    if args.out == SEED_PATH:
        NOTICE_PATH.write_text(notice(seed), encoding="utf-8")
    people = sum(len(one["people"]) for one in seed["archives"])
    places = sum(len(one["places"]) for one in seed["archives"])
    print(f"build_seed: {people} people, {places} places, {len(seed['wikidata'])} items")
    return 0


if __name__ == "__main__":
    sys.exit(main())
