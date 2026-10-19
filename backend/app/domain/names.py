"""Personal names in any script: display forms, the script a name is written
in, and a search key that matches across scripts.

The search key holds the casefolded, diacritics-free text and its Ukrainian
national (KMU 2010) Latin transliteration, so "Kovalenko" finds "Коваленко".
Everything is computed here, in Python: no database collation is involved.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from typing import Literal

Script = Literal["latin", "cyrillic", "other"]

# Ukrainian national transliteration (KMU resolution 55, 2010): the first
# form is used at the start of a word, the second elsewhere.
_INITIAL_FORMS = {
    "є": ("ye", "ie"),
    "ї": ("yi", "i"),
    "й": ("y", "i"),
    "ю": ("yu", "iu"),
    "я": ("ya", "ia"),
}
_LETTERS = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "h",
    "ґ": "g",
    "д": "d",
    "е": "e",
    "ж": "zh",
    "з": "z",
    "и": "y",
    "і": "i",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "kh",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "shch",
    "ь": "",
    # Old and Russian spellings found in records ("Николай Петровичъ").
    "ъ": "",
    "ы": "y",
    "э": "e",
    "ё": "io",
    "ѣ": "e",
}
_APOSTROPHES = "'’ʼ`"


def _is_word_start(text: str, index: int) -> bool:
    return index == 0 or not text[index - 1].isalpha() and text[index - 1] not in _APOSTROPHES


def transliterate(text: str) -> str:
    """Cyrillic letters in KMU 2010 Latin; other characters stay as written.
    Works on lower-case text (the search key is casefolded first)."""

    out: list[str] = []
    for index, char in enumerate(text):
        if char in _APOSTROPHES:
            continue
        if char in _INITIAL_FORMS:
            initial, inner = _INITIAL_FORMS[char]
            out.append(initial if _is_word_start(text, index) else inner)
        elif char == "г" and index > 0 and text[index - 1] == "з":
            # "зг" is "zgh" (Zghurskyi), keeping it apart from "zh" (ж).
            out.append("gh")
        else:
            out.append(_LETTERS.get(char, char))
    return "".join(out)


def fold(text: str) -> str:
    """Casefolded, without diacritics and apostrophes, single-spaced."""

    decomposed = unicodedata.normalize("NFKD", text.casefold())
    stripped = "".join(char for char in decomposed if not unicodedata.combining(char))
    stripped = "".join(char for char in stripped if char not in _APOSTROPHES)
    return " ".join(stripped.split())


def search_forms(text: str) -> list[str]:
    """The forms of a query word or a name the key matches on: as written and
    transliterated."""

    lowered = unicodedata.normalize("NFC", text.casefold())
    forms = [fold(lowered)]
    latin = fold(transliterate(lowered))
    if latin not in forms:
        forms.append(latin)
    return [form for form in forms if form]


def search_key(parts: Iterable[str | None]) -> str:
    text = " ".join(part for part in parts if part)
    return " ".join(search_forms(text))


def sort_key(text: str | None) -> str:
    """How a name part sorts: transliterated, so Коваленко sits with Kovalenko."""

    if not text:
        return ""
    return fold(transliterate(unicodedata.normalize("NFC", text.casefold())))


def script(parts: Iterable[str | None]) -> Script:
    """The script most of the name's letters are written in."""

    counts = {"latin": 0, "cyrillic": 0, "other": 0}
    for part in parts:
        for char in part or "":
            if not char.isalpha():
                continue
            name = unicodedata.name(char, "")
            if name.startswith("CYRILLIC"):
                counts["cyrillic"] += 1
            elif name.startswith("LATIN"):
                counts["latin"] += 1
            else:
                counts["other"] += 1
    if not any(counts.values()):
        return "latin"
    return max(counts, key=lambda key: counts[key])  # type: ignore[return-value]


def full_name(given: str | None, patronymic: str | None, surname: str | None) -> str:
    """Given name, patronymic and surname; "Unknown" when none is known."""

    text = " ".join(part for part in (given, patronymic, surname) if part)
    return text or "Unknown"


__all__ = [
    "Script",
    "fold",
    "full_name",
    "script",
    "search_forms",
    "search_key",
    "sort_key",
    "transliterate",
]
