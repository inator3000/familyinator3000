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
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from uuid import UUID

from app.domain import names as name_rules

YEARS = 2
# At most this many possible duplicates of one person, the nearest births first: an archive
# whose names all share one key (numbered placeholders, a key without its digits) would
# otherwise pair everyone with everyone.
LIMIT = 10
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
    limit: int | None = None,
) -> dict[UUID, list[tuple[UUID, str]]]:
    """For each of ``focus``, its possible duplicates among ``candidates`` with the
    reason, not counting a dismissed pair; with ``limit``, at most that many. Indexed by
    name key and birth year, and by name key and parents: only people ``why`` may pair are
    compared."""

    by_id = {candidate.id: candidate for candidate in candidates}
    by_year: dict[tuple[str, str], dict[int | None, list[Candidate]]] = defaultdict(
        lambda: defaultdict(list)
    )
    by_parents: dict[tuple[tuple[str, str], frozenset[UUID]], list[Candidate]] = defaultdict(list)
    for candidate in sorted(by_id.values(), key=lambda candidate: candidate.id):
        for key in candidate.keys:
            by_year[key][candidate.birth_year].append(candidate)
            if candidate.parents:
                by_parents[(key, candidate.parents)].append(candidate)
    found: dict[UUID, list[tuple[UUID, str]]] = {}
    for person_id in focus:
        me = by_id.get(person_id)
        if me is None:
            continue
        seen: dict[UUID, str] = {}
        for other in _comparable(me, by_year, by_parents):
            if limit is not None and len(seen) >= limit:
                break
            if other.id in seen or pair(me.id, other.id) in dismissed:
                continue
            reason = why(me, other)
            if reason is not None:
                seen[other.id] = reason
        found[person_id] = list(seen.items())
    return found


def _comparable(
    me: Candidate,
    by_year: dict[tuple[str, str], dict[int | None, list[Candidate]]],
    by_parents: dict[tuple[tuple[str, str], frozenset[UUID]], list[Candidate]],
) -> Iterator[Candidate]:
    """Whom ``why`` may pair with ``me``: births of its keys at most ``YEARS`` apart, the
    nearest first, then the children of its parents with its keys."""

    keys = sorted(me.keys)
    if me.birth_year is not None:
        for offset in sorted(range(-YEARS, YEARS + 1), key=abs):
            for key in keys:
                if key in by_year:
                    yield from by_year[key].get(me.birth_year + offset, ())
    if me.parents:
        for key in keys:
            yield from by_parents.get((key, me.parents), ())
