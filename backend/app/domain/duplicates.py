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


class Index:
    """Candidates by name key and birth year, and by name key and parents: only people
    ``why`` may pair are ever compared."""

    def __init__(self, candidates: Iterable[Candidate] = ()) -> None:
        self.by_year: dict[tuple[str, str], dict[int | None, list[Candidate]]] = defaultdict(
            lambda: defaultdict(list)
        )
        self.by_parents: dict[tuple[tuple[str, str], frozenset[UUID]], list[Candidate]] = (
            defaultdict(list)
        )
        # Those of ``by_parents`` with no birth year: the only ones someone with a birth
        # year can match by parents alone.
        self.undated: dict[tuple[tuple[str, str], frozenset[UUID]], list[Candidate]] = defaultdict(
            list
        )
        for candidate in candidates:
            self.add(candidate)

    def add(self, candidate: Candidate) -> None:
        for key in candidate.keys:
            self.by_year[key][candidate.birth_year].append(candidate)
            if candidate.parents:
                self.by_parents[(key, candidate.parents)].append(candidate)
                if candidate.birth_year is None:
                    self.undated[(key, candidate.parents)].append(candidate)

    def comparable(self, me: Candidate) -> Iterator[Candidate]:
        """Whom ``why`` may pair with ``me``: births of its keys at most ``YEARS`` apart, the
        nearest first, then the children of its parents with its keys."""

        keys = sorted(me.keys)
        if me.birth_year is not None:
            for offset in sorted(range(-YEARS, YEARS + 1), key=abs):
                for key in keys:
                    if key in self.by_year:
                        yield from self.by_year[key].get(me.birth_year + offset, ())
        if me.parents:
            siblings = self.by_parents if me.birth_year is None else self.undated
            for key in keys:
                yield from siblings.get((key, me.parents), ())

    def matches(self, me: Candidate) -> bool:
        """Whether anyone here may be ``me``: stops at the first."""

        return any(why(me, other) is not None for other in self.comparable(me))


def find(
    focus: Iterable[UUID],
    candidates: Iterable[Candidate],
    dismissed: set[tuple[UUID, UUID]] = frozenset(),  # type: ignore[assignment]
    *,
    limit: int,
) -> dict[UUID, list[tuple[UUID, str]]]:
    """For each of ``focus``, its possible duplicates among ``candidates`` with the
    reason, not counting a dismissed pair, at most ``limit``."""

    by_id = {candidate.id: candidate for candidate in candidates}
    index = Index(sorted(by_id.values(), key=lambda candidate: candidate.id))
    found: dict[UUID, list[tuple[UUID, str]]] = {}
    for person_id in focus:
        me = by_id.get(person_id)
        if me is None:
            continue
        seen: dict[UUID, str] = {}
        for other in index.comparable(me):
            if len(seen) >= limit:
                break
            if other.id in seen or pair(me.id, other.id) in dismissed:
                continue
            reason = why(me, other)
            if reason is not None:
                seen[other.id] = reason
        found[person_id] = list(seen.items())
    return found
