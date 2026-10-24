"""Possible duplicates: two records of the archive that may be one person.

Two people are a possible duplicate when one name of each has the same given name and
surname in any script, and either their birth years are at most ``YEARS`` apart or they
have the same parents and no birth years that say otherwise (two children of one couple
given the same name years apart are siblings, a namesake after an early death).

A name is compared by its key: the Ukrainian national (KMU 2010) transliteration with the
old and Russian letters (``app.domain.names``), casefolded, without diacritics,
apostrophes or anything but letters (ł read as l), ``y`` read as ``i`` and a doubled
letter as one: so Іван, Иван, Ivan and İvan are one key, and so are Григорій, Григорий
and Hryhorii, and Michał and Michal.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from uuid import UUID

from app.domain import names as name_rules

YEARS = 2
_NOT_LETTERS = re.compile(r"[^a-z]+")
# Latin letters NFKD does not take apart (Polish metric books write Łukasz, Michał).
_UNDECOMPOSED = str.maketrans(
    {"ł": "l", "ø": "o", "đ": "d", "ð": "d", "ß": "ss", "æ": "ae", "œ": "oe"}
)
_DOUBLED = re.compile(r"(.)\1+")


@lru_cache(maxsize=16384)
def match_key(text: str | None) -> str:
    """The form a given name or a surname is compared by ('' for none). Kept per text: an
    archive's names repeat, and the tree's cards check every name of it."""

    if not text:
        return ""
    lowered = unicodedata.normalize("NFC", text.casefold())
    latin = name_rules.fold(name_rules.transliterate(lowered).translate(_UNDECOMPOSED))
    letters = _NOT_LETTERS.sub("", latin.replace("y", "i"))
    return _DOUBLED.sub(r"\1", letters)


@dataclass(frozen=True)
class Candidate:
    """What the check reads of one person."""

    id: UUID
    # (given key, surname key) of each name that has both.
    keys: frozenset[tuple[str, str]]
    birth_year: int | None
    parents: frozenset[UUID]


def name_keys(names: Iterable[tuple[str | None, str | None]]) -> frozenset[tuple[str, str]]:
    found = set()
    for given, surname in names:
        key = (match_key(given), match_key(surname))
        if all(key):
            found.add(key)
    return frozenset(found)


def why(a: Candidate, b: Candidate) -> str | None:
    """``years`` or ``parents`` when the two may be one person, else None."""

    if a.id == b.id or not a.keys & b.keys:
        return None
    if a.birth_year is not None and b.birth_year is not None:
        if abs(a.birth_year - b.birth_year) <= YEARS:
            return "years"
        return None
    if a.parents and a.parents == b.parents:
        return "parents"
    return None


def pair(a: UUID, b: UUID) -> tuple[UUID, UUID]:
    """The pair as it is stored: the lower id first."""

    return (a, b) if a < b else (b, a)


def find(
    focus: Iterable[UUID],
    candidates: Iterable[Candidate],
    dismissed: set[tuple[UUID, UUID]] = frozenset(),  # type: ignore[assignment]
) -> dict[UUID, list[tuple[UUID, str]]]:
    """For each of ``focus``, its possible duplicates among ``candidates`` with the
    reason, not counting a dismissed pair. Bucketed by name key: only people sharing a
    key are compared."""

    by_id = {candidate.id: candidate for candidate in candidates}
    buckets: dict[tuple[str, str], list[Candidate]] = defaultdict(list)
    for candidate in by_id.values():
        for key in candidate.keys:
            buckets[key].append(candidate)
    found: dict[UUID, list[tuple[UUID, str]]] = {}
    for person_id in focus:
        me = by_id.get(person_id)
        if me is None:
            continue
        seen: dict[UUID, str] = {}
        for key in me.keys:
            for other in buckets[key]:
                if other.id in seen or pair(me.id, other.id) in dismissed:
                    continue
                reason = why(me, other)
                if reason is not None:
                    seen[other.id] = reason
        found[person_id] = list(seen.items())
    return found
