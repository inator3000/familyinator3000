"""What a person's records say about them: lifespan, living, conflicts, age.

Pure functions over plain facts; the application layer gathers the facts
(the person's own events and the birth dates of their relatives).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date

from app.domain import dates
from app.domain.dates import GenealogicalDate

INDIVIDUAL_EVENT_TYPES = (
    "birth",
    "baptism",
    "death",
    "burial",
    "cremation",
    "residence",
    "move",
    "occupation",
    "education",
    "military_service",
    "emigration",
    "immigration",
    "census",
    "custom",
)
FAMILY_EVENT_TYPES = ("marriage", "divorce", "engagement", "annulment", "separation", "custom")
EVENT_TYPES = tuple(dict.fromkeys(INDIVIDUAL_EVENT_TYPES + FAMILY_EVENT_TYPES))
# Types that happen once in a life: two of them are competing claims, and
# claims that cannot both be true are a conflict. A second residence is not.
SINGLE_EVENT_TYPES = ("birth", "baptism", "death", "burial", "cremation")
DEATH_TYPES = ("death", "burial", "cremation")
ENDING_TYPES = ("divorce", "annulment", "separation")
# Nobody alive was born longer ago than this.
LIVING_MAX_YEARS = 110
# Each generation is at least this many years older than the next: an
# ancestor g generations up is not alive once that descendant was born more
# than 110 − 15·g years ago (a child 95, a grandchild 80, ...).
GENERATION_MIN_YEARS = 15
# How far down the walk looks: at 8 generations the bound (−10 years) would
# make any birth at all proof of death.
DESCENDANT_GENERATIONS = 7


def descendant_max_years(generations: int) -> int:
    """Years after which a descendant ``generations`` down proves the
    ancestor dead (child 95, grandchild 80, great-grandchild 65, ...)."""

    return LIVING_MAX_YEARS - GENERATION_MIN_YEARS * generations


@dataclass(frozen=True)
class EventFact:
    """One event the person is a principal of."""

    type: str
    date: GenealogicalDate | None
    preferred: bool
    description: str | None = None
    order: int = 0
    # What the caller knows the event by (its id); not part of the fact.
    ref: object = field(default=None, compare=False)


@dataclass(frozen=True)
class RelativeBirth:
    """A relative's preferred birth date; ``ref`` is what the caller knows
    them by (their id)."""

    birth: GenealogicalDate | None
    ref: object = field(default=None, compare=False)
    # Descendants only: 1 a child, 2 a grandchild, ...
    generations: int = 1


@dataclass(frozen=True)
class RelativeBirths:
    """Preferred birth dates of the people whose ages bound this person's:
    descendants up to ``DESCENDANT_GENERATIONS`` down (one entry per
    generation count they are reached at), partners and siblings."""

    descendants: Sequence[RelativeBirth] = ()
    partners: Sequence[RelativeBirth] = ()
    siblings: Sequence[RelativeBirth] = ()


@dataclass(frozen=True)
class LivingEvidence:
    """What the records say about whether a person is living, ignoring the
    override: the decision and the fact it rests on."""

    living: bool
    reason: str
    # The birth year used (the latest year the date can mean), or the year of
    # the recorded death.
    year: int | None = None
    relative: object = None
    relation: str | None = None
    generations: int | None = None
    # The date the reason rests on (own, relative's or descendant's birth, or
    # the death, burial or cremation).
    date: GenealogicalDate | None = None


@dataclass(frozen=True)
class Line:
    """The strongest evidence a person passes up to a new ancestor: the person
    themself (``generations`` 0) or a descendant, born in ``year`` (at the
    latest on ``latest``)."""

    ref: object
    year: int
    generations: int
    date: GenealogicalDate
    latest: date


@dataclass(frozen=True)
class Vitals:
    birth: EventFact | None
    death: EventFact | None
    living: bool
    lifespan: str
    approx: bool
    conflicts: list[str] = field(default_factory=list)
    occupation: str | None = None
    age: int | None = None
    age_at_death: int | None = None


def preferred(events: Iterable[EventFact], event_type: str) -> EventFact | None:
    candidates = [event for event in events if event.type == event_type]
    for event in candidates:
        if event.preferred:
            return event
    return candidates[0] if candidates else None


def years_before(today: date, years: int) -> date:
    try:
        return today.replace(year=today.year - years)
    except ValueError:  # 29 February
        return today.replace(year=today.year - years, day=28)


def _latest(birth: GenealogicalDate | None) -> date | None:
    return birth.latest if birth is not None else None


def _born_before(birth: GenealogicalDate | None, cutoff: date) -> bool:
    latest = _latest(birth)
    return latest is not None and latest < cutoff


def _evidence(birth: GenealogicalDate | None, generations: int) -> date | None:
    """How strongly a birth bounds an ancestor, by the day: the latest day it
    can mean, 15 years earlier per generation (the earlier, the stronger; before
    110 years ago: not alive)."""

    latest = _latest(birth)
    if latest is None:
        return None
    return years_before(latest, GENERATION_MIN_YEARS * generations)


Relatives = RelativeBirths | Callable[[], RelativeBirths]


def living_evidence(
    events: Sequence[EventFact], relatives: Relatives, today: date
) -> LivingEvidence:
    """Dead with any death, burial or cremation; with a birth date, dead when
    born more than 110 years ago; without one, dead when a descendant g
    generations down (1 ≤ g ≤ 7) was born more than 110 − 15·g years ago or a
    partner or sibling more than 110. Anyone else counts as living (private).

    ``relatives`` may be a function: it is called only when no own date
    decides."""

    for event_type in DEATH_TYPES:
        death = preferred(events, event_type)
        if death is not None and death.date is not None and death.date.start is not None:
            return LivingEvidence(
                False, "death_recorded", year=death.date.start.year, date=death.date
            )
    if any(event.type in DEATH_TYPES for event in events):
        return LivingEvidence(False, "death_recorded")
    birth = preferred(events, "birth")
    born = birth.date if birth is not None else None
    latest = _latest(born)
    if latest is not None:
        if latest < years_before(today, LIVING_MAX_YEARS):
            return LivingEvidence(False, "born_over_110", year=latest.year, date=born)
        return LivingEvidence(True, "born_recently", year=latest.year, date=born)
    known = relatives() if callable(relatives) else relatives
    proof: tuple[int, RelativeBirth] | None = None
    # Nearer generations first, so a tie names the nearer one.
    for descendant in sorted(known.descendants, key=lambda item: item.generations):
        if not 1 <= descendant.generations <= DESCENDANT_GENERATIONS:
            continue
        cutoff = years_before(today, descendant_max_years(descendant.generations))
        if not _born_before(descendant.birth, cutoff):
            continue
        strength = _evidence(descendant.birth, descendant.generations)
        assert strength is not None
        if proof is None or strength < proof[0]:
            proof = (strength, descendant)
    if proof is not None:
        descendant = proof[1]
        return LivingEvidence(
            False,
            "descendant_born",
            year=_latest(descendant.birth).year,  # type: ignore[union-attr]
            relative=descendant.ref,
            generations=descendant.generations,
            date=descendant.birth,
        )
    oldest_living = years_before(today, LIVING_MAX_YEARS)
    oldest: tuple[date, str, RelativeBirth] | None = None
    for relation, group in (("partner", known.partners), ("sibling", known.siblings)):
        for other in group:
            other_latest = _latest(other.birth)
            if other_latest is None or not other_latest < oldest_living:
                continue
            if oldest is None or other_latest < oldest[0]:
                oldest = (other_latest, relation, other)
    if oldest is not None:
        return LivingEvidence(
            False,
            "relative_born",
            year=oldest[0].year,
            relative=oldest[2].ref,
            relation=oldest[1],
            date=oldest[2].birth,
        )
    return LivingEvidence(True, "no_dates")


def is_living(
    events: Sequence[EventFact],
    living_override: bool | None,
    relatives: Relatives,
    today: date,
) -> bool:
    """The override when set, else what the records say (``living_evidence``)."""

    if living_override is not None:
        return living_override
    return living_evidence(events, relatives, today).living


def oldest_line(
    own_birth: GenealogicalDate | None,
    descendants: Sequence[RelativeBirth],
    today: date,
    ref: object = None,
) -> Line | None:
    """The strongest evidence a new parent of this person would inherit: the
    person's own birth (generations 0) or a descendant's that the parent can
    still use (g ≤ 6, so the parent's g + 1 stays in the walk) whose latest
    birth day, 15 years earlier per generation, is the earliest; ties keep the
    nearer generation. A new parent is not alive when ``latest`` lies more than
    110 − 15·(generations + 1) years before today, by the day (``years_before``)."""

    best: tuple[date, Line] | None = None
    candidates = [RelativeBirth(own_birth, ref, 0), *descendants]
    for candidate in sorted(candidates, key=lambda item: item.generations):
        if not 0 <= candidate.generations < DESCENDANT_GENERATIONS:
            continue
        strength = _evidence(candidate.birth, candidate.generations)
        if strength is None:
            continue
        if best is None or strength < best[0]:
            latest = _latest(candidate.birth)
            assert candidate.birth is not None and latest is not None
            best = (
                strength,
                Line(candidate.ref, latest.year, candidate.generations, candidate.birth, latest),
            )
    return best[1] if best else None


def conflicts(events: Sequence[EventFact]) -> list[str]:
    """Once-in-a-life event types with two claims that cannot both be true
    (14 May 1921 against 1923; abt. 1890 against 1891 is no conflict)."""

    found = []
    for event_type in SINGLE_EVENT_TYPES:
        dated = [event.date for event in events if event.type == event_type and event.date]
        if any(
            not dates.intersects(first, second)
            for index, first in enumerate(dated)
            for second in dated[index + 1 :]
        ):
            found.append(event_type)
    return found


def conflicting_refs(events: Sequence[EventFact]) -> list[object]:
    """The claims in a conflict: each dated once-in-a-life event that cannot
    be true together with another claim of its type (their ``ref``s)."""

    found: list[object] = []
    for event_type in SINGLE_EVENT_TYPES:
        dated = [event for event in events if event.type == event_type and event.date]
        for event in dated:
            if any(
                other is not event and not dates.intersects(event.date, other.date)  # type: ignore[arg-type]
                for other in dated
            ):
                found.append(event.ref)
    return found


def _whole_years(start: date, end: date) -> int:
    return end.year - start.year - ((end.month, end.day) < (start.month, start.day))


def age_between(start: GenealogicalDate | None, end: date | GenealogicalDate | None) -> int | None:
    """Whole years from ``start`` to ``end`` when every day both can mean gives
    the same number."""

    if start is None or start.earliest is None or start.latest is None or end is None:
        return None
    if isinstance(end, date):
        end_low = end_high = end
    else:
        if end.earliest is None or end.latest is None:
            return None
        end_low, end_high = end.earliest, end.latest
    youngest = _whole_years(start.latest, end_low)
    oldest = _whole_years(start.earliest, end_high)
    return youngest if youngest == oldest and youngest >= 0 else None


def lifespan(
    birth: GenealogicalDate | None, death: GenealogicalDate | None, *, living: bool
) -> str:
    """``1921–1998``, ``abt. 1890–1933``, ``abt. 1860–bef. 1920``, ``b. 1952``
    for the living, ``abt. 1865–?`` for the dead without a death date."""

    born = dates.short(birth) if birth is not None and birth.start is not None else None
    died = dates.short(death) if death is not None and death.start is not None else None
    if living and died is None:
        return f"b. {born}" if born else "no dates"
    if born is None and died is None:
        return "no dates"
    return f"{born or '?'}–{died or '?'}"


def vitals(
    events: Sequence[EventFact],
    living_override: bool | None,
    relatives: Relatives,
    today: date,
) -> Vitals:
    birth = preferred(events, "birth")
    death = preferred(events, "death")
    living = is_living(events, living_override, relatives, today)
    birth_date = birth.date if birth else None
    death_date = death.date if death else None
    if death_date is None:
        burial = preferred(events, "burial") or preferred(events, "cremation")
        end_date = burial.date if burial else None
    else:
        end_date = death_date
    occupations = sorted(
        (event for event in events if event.type == "occupation" and event.description),
        key=lambda event: (
            event.date.sort_key if event.date and event.date.sort_key is not None else -1,
            event.order,
        ),
    )
    return Vitals(
        birth=birth,
        death=death,
        living=living,
        lifespan=lifespan(birth_date, death_date, living=living),
        approx=any(value is not None and not value.is_exact for value in (birth_date, death_date)),
        conflicts=conflicts(events),
        occupation=occupations[-1].description if occupations else None,
        age=age_between(birth_date, today) if living else None,
        age_at_death=None if living else age_between(birth_date, end_date),
    )


__all__ = [
    "DEATH_TYPES",
    "DESCENDANT_GENERATIONS",
    "ENDING_TYPES",
    "EVENT_TYPES",
    "FAMILY_EVENT_TYPES",
    "GENERATION_MIN_YEARS",
    "INDIVIDUAL_EVENT_TYPES",
    "LIVING_MAX_YEARS",
    "SINGLE_EVENT_TYPES",
    "EventFact",
    "Line",
    "LivingEvidence",
    "RelativeBirth",
    "RelativeBirths",
    "Vitals",
    "age_between",
    "conflicting_refs",
    "conflicts",
    "descendant_max_years",
    "is_living",
    "lifespan",
    "living_evidence",
    "oldest_line",
    "preferred",
    "vitals",
]


# -- photo gap -------------------------------------------------------------------

# How old the newest photo of a living person may be before research asks for a recent one:
# children change faster, so under ADULT_AGE the limit is shorter.
PHOTO_YEARS = 10
PHOTO_YEARS_MINOR = 5
ADULT_AGE = 18

# Photography spread from 1839; a person who died before PHOTO_ERA, or was born a lifetime
# (PHOTO_LIFETIME years) before it with no death date, can have no photo to look for.
PHOTO_ERA = 1850
PHOTO_LIFETIME = 100

PHOTO_RULE = (
    "Research's Photo gap (null: nothing to ask for): 'none' when no photo or scan is linked"
    " to them (documents do not count), living or not, unless they lived before photography:"
    f" their death is dated and its stated end lies before {PHOTO_ERA}, or without a death date"
    f" their birth's stated end lies before {PHOTO_ERA - PHOTO_LIFETIME}. For the living only:"
    f" 'old' when the newest dated one ended more than {PHOTO_YEARS} years ago"
    f" ({PHOTO_YEARS_MINOR} under {ADULT_AGE}), 'undated' when none of them is dated (a dead"
    " person with any photo is null). A date counts by the last day it states ('abt. 2010' by"
    " 2010, 'bet. 2008 and 2012' by 2012; an open end such as 'aft. 2010' reaches today, and a"
    f" birth or death with an open end is never before {PHOTO_ERA}); a person is under"
    f" {ADULT_AGE} when the last day their preferred birth states is less than {ADULT_AGE}"
    f" years ago, and without a birth date the {PHOTO_YEARS}-year limit holds"
)


def _before_photography(birth: GenealogicalDate | None, death: GenealogicalDate | None) -> bool:
    """Died before PHOTO_ERA by a dated death, or without one born a lifetime before it."""

    if death is not None and death.start is not None:
        end = dates.stated_end(death)
        return end is not None and end.year < PHOTO_ERA
    end = dates.stated_end(birth) if birth is not None else None
    return end is not None and end.year < PHOTO_ERA - PHOTO_LIFETIME


def photo_gap(
    *,
    living: bool,
    birth: GenealogicalDate | None,
    death: GenealogicalDate | None,
    photos: Sequence[GenealogicalDate | None],
    today: date,
) -> str | None:
    """'none', 'old' or 'undated' (PHOTO_RULE); None: nothing to ask for."""

    if not photos:
        return None if _before_photography(birth, death) else "none"
    if not living:
        return None
    ends = [
        dates.stated_end(photo) or today
        for photo in photos
        if photo is not None and photo.start is not None
    ]
    if not ends:
        return "undated"
    born = dates.stated_end(birth) if birth is not None else None
    minor = born is not None and born > dates.years_before(today, ADULT_AGE)
    limit = PHOTO_YEARS_MINOR if minor else PHOTO_YEARS
    return "old" if max(ends) < dates.years_before(today, limit) else None
