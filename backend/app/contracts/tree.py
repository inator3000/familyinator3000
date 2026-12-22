"""Schemas of the tree window, the home person and the dashboard."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from inator_backend_kit import StrictRequestModel, StrictResponseModel
from pydantic import AfterValidator, Field

from app.contracts.people import (
    SHOWN_KIND,
    SUGGESTION_RULE,
    ChildRelation,
    FamilyKind,
    PersonSummaryOut,
    PhotoGap,
    SuggestionKind,
)
from app.contracts.place_refs import CITY_RULE, CityOut, PlaceAtOut
from app.contracts.research import SuggestionGroup
from app.domain.graph import MAX_WINDOW, WINDOW_CAP
from app.domain.people import PHOTO_RULE

# A saved generation limit: 0 to MAX_WINDOW generations; null is all of them.
Generations = Annotated[int, Field(strict=True, ge=0, le=MAX_WINDOW)]


class TreeMode(StrEnum):
    """Which relatives the tree shows, narrowest first."""

    DIRECT = "direct"
    DIRECT_SIBLINGS = "direct_siblings"
    BLOOD = "blood"
    ALL = "all"


class TreeScope(StrEnum):
    """What `GET /api/tree` cuts: one of the tree modes, or the family card."""

    DIRECT = "direct"
    DIRECT_SIBLINGS = "direct_siblings"
    BLOOD = "blood"
    ALL = "all"
    FAMILY = "family"


TREE_MODE_DESCRIPTION = (
    "direct: the focus with partners, ancestors and descendants (co-parents only so every"
    " child hangs from its couple); direct_siblings: plus the brothers and sisters (full and"
    " half) of the focus and of each ancestor; blood: plus everyone descending from an"
    " ancestor in the window, with co-parents; all: everyone linked to the focus through any"
    f" family inside the window (in-laws, step relatives), the nearest {WINDOW_CAP} people at"
    " most (the other modes drop whole outer generations to stay within it); family (not a"
    " tree setting): a person's family card, their families and their parents with every"
    " family of each parent, siblings' own families left out; at most one generation each"
    " way, the answer's `up` / `down` say how far it went"
)


class KinshipOut(StrictResponseModel):
    """How one person is related to another, named from the closest relationship.
    Step relatives come from partnerships (a parent's partner who is no parent, a
    partner's child who is not one's own), never from a stored link."""

    name: str = Field(
        description="English, lower case, read as '<person> is <other>'s {name}': father,"
        " great-grandmother, 3rd great-grandfather, half-brother, first cousin once removed,"
        " sister-in-law, stepfather, wife's first cousin, relative by marriage"
    )
    coefficient: str | None = Field(
        description="The coefficient of relationship as an exact reduced fraction ('1/2',"
        " '1/8', '5/32'), summed over every line of descent; null when it is 0 (in-laws, step"
        " relatives through a partnership and adoptive-only relatives) and when it cannot be worked out because one of the"
        " two is on or below a loop of parent records"
    )
    blood: bool = Field(description="Whether the coefficient is above 0 (false when it is null)")


class TreePersonOut(PersonSummaryOut):
    generation: int = Field(description="Relative to the focus; negative for ancestors")
    city: CityOut | None = Field(description=CITY_RULE + "; null when neither has a place")

    kinship: KinshipOut | None = Field(
        description="How this person is related to `anchor_id`, the person in the centre (the"
        " Home person only while they are the focus); null for the anchor themself and when the"
        " two are not connected"
    )
    photo: PhotoGap | None = Field(description=PHOTO_RULE)
    suggestions: list[SuggestionKind] = Field(
        description="The kind of each of the person's research suggestions, one per "
        "suggestion in their order (the person page's `suggestions`). " + SUGGESTION_RULE
    )


class TreeChildOut(StrictResponseModel):
    person_id: UUID
    relation1: ChildRelation = Field(description="The child's relation to partner1")
    relation2: ChildRelation = Field(description="The child's relation to partner2")
    position: int


class TreeFamilyOut(StrictResponseModel):
    id: UUID
    partner1_id: UUID | None
    partner2_id: UUID | None
    kind: FamilyKind = Field(description=SHOWN_KIND)
    children: list[TreeChildOut] = Field(description="The children inside the window")
    marriage: str | None = Field(description="Display form of the marriage date")
    divorce: str | None
    ended: bool


class MissingParentsOut(StrictResponseModel):
    person_id: UUID
    family_id: UUID | None = Field(description="The birth family to add into; null when none")
    missing: int = Field(description="How many parents the birth family lacks: 1 or 2")
    direct: bool = Field(
        description="On the focus's or its partners' own lines (the tree's 'add parents' slots)"
    )


class HiddenRelativesOut(StrictResponseModel):
    person_id: UUID
    hidden: int = Field(description="Relatives beyond the window, for a '+N' pill")


class TreeOut(StrictResponseModel):
    """A bounded subgraph around the focus; laying it out is the client's job."""

    focus_id: UUID | None = Field(description="Null when the archive has nobody yet")
    home_id: UUID | None = Field(
        description="Your Home person in this archive, whether the window holds them or not;"
        " null when you have none"
    )
    anchor_id: UUID | None = Field(
        description="Whom every `kinship` in `people` is counted from: the person in the centre"
        " (`focus_id`), whether or not they are your Home person; null when the archive has"
        " nobody yet"
    )
    up: int | None = Field(
        description="Generations of ancestors the window reaches; nearer than asked when the"
        " cap dropped outer generations, null for all of them"
    )
    down: int | None = Field(
        description="Generations of descendants the window reaches; nearer than asked when the"
        " cap dropped outer generations, null for all of them"
    )
    mode: TreeScope = Field(description=TREE_MODE_DESCRIPTION)
    total: int = Field(
        description="People this mode reaches inside the generations asked for; more than"
        " `people` when the window stopped at its cap (fewer generations show everyone)"
    )
    people: list[TreePersonOut]
    families: list[TreeFamilyOut]
    missing_parents: list[MissingParentsOut] = Field(
        description="Empty while the archive has parents suggestions off"
    )
    more_up: list[HiddenRelativesOut]
    more_down: list[HiddenRelativesOut]
    suggestions_off: list[SuggestionGroup] = Field(
        description="The research suggestion groups the archive turned off (`GET "
        "/api/research-settings`): none of their suggestions is in `people`, so the legend "
        "leaves out their chips"
    )


class CardField(StrEnum):
    """An extra line a tree card can show under the name."""

    PATRONYMIC = "patronymic"
    AGE = "age"
    CITY = "city"
    RELATION = "relation"
    DISTANCE = "distance"


class AvatarSize(StrEnum):
    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"


class CardStyle(StrEnum):
    SIDE = "side"
    TOP = "top"


class RelationLanguage(StrEnum):
    EN = "en"
    UK = "uk"


DEFAULT_CARD_FIELDS = (CardField.PATRONYMIC,)
CARD_FIELDS_DESCRIPTION = (
    "The extra lines tree cards show: patronymic, age, city, relation (to the person in the"
    " centre, `anchor_id` of `GET /api/tree`), distance (the coefficient of relationship);"
    " each at most once, in any order (cards draw them in a fixed one); empty for none. The"
    " default is the patronymic"
)


def _unique_card_fields(fields: list[CardField] | None) -> list[CardField] | None:
    if fields is not None and len(set(fields)) != len(fields):
        raise ValueError("each card field may be listed once")
    return fields


CardFields = Annotated[list[CardField], AfterValidator(_unique_card_fields)]


class TreePathLinkKind(StrEnum):
    PARENT = "parent"
    CHILD = "child"
    PARTNER = "partner"


class TreePathLinkOut(StrictResponseModel):
    from_id: UUID
    to_id: UUID
    kind: TreePathLinkKind = Field(description="What `to_id` is of `from_id`")
    family_id: UUID = Field(description="The family that joins the two")


class TreePathOut(StrictResponseModel):
    """The chain the relationship name describes: through the nearest common ancestor
    for a blood relative, through the marriage for an in-law."""

    kinship: KinshipOut | None = Field(
        description="How `to` is related to `from`; null when they are the same person or"
        " not connected"
    )
    people: list[UUID] = Field(
        description="The chain from `from` to `to`, both included; empty when they are not"
        " connected, just `from` when they are the same person"
    )
    links: list[TreePathLinkOut] = Field(description="One per consecutive pair of `people`")
    turn_partners: list[UUID] = Field(
        description="Where the chain turns from a parent down to another child (a `parent`"
        " link followed by a `child` link), the other parents those two children share by"
        " their child links (birth, unknown, adopted, foster): the second partner"
        " of a couple above full siblings, nobody above half siblings. In chain order, no"
        " duplicates, never a person already in `people`"
    )


class TreeSettingsOut(StrictResponseModel):
    """Your tree view in this archive, the same on every device."""

    mode: TreeMode = Field(description="The relatives `GET /api/tree` shows without `mode`")
    newer_on_top: bool = Field(
        description="Draw descendants above and ancestors below (the default); false: ancestors on top"
    )
    family_sides: bool = Field(
        description="Mark each relative's family side (the focus's father's and mother's, the"
        " partner's father's and mother's) with a coloured stripe; on by default"
    )
    ancestors: Generations | None = Field(
        description="Generations of ancestors `GET /api/tree` shows without `up`; null (the"
        " default) for all of them"
    )
    descendants: Generations | None = Field(
        description="Generations of descendants `GET /api/tree` shows without `down`; null"
        " (the default) for all of them"
    )
    card_fields: list[CardField] = Field(description=CARD_FIELDS_DESCRIPTION)
    avatar_size: AvatarSize = Field(
        description="The portrait on tree cards: small (the default), medium or large"
    )
    card_style: CardStyle = Field(
        description="side: the portrait left of the name (the default); top: above it"
    )
    minimap: bool = Field(
        description="Show a minimap of the whole tree when it does not fit; on by default"
    )
    generation_labels: bool = Field(
        description="Label each row with its generation (Parents, Grandparents, …) at the"
        " side; on by default"
    )
    relation_language: RelationLanguage = Field(
        description="The language of the relation names from the person in the centre"
        " (`anchor_id`) and on the path (`kinship.name` of `GET /api/tree` and `GET"
        " /api/tree/path`): en (the default) or uk. Nothing else changes language. A request's own `relation_language` wins"
    )


class TreeSettingsPatch(StrictRequestModel):
    """Only the fields sent change; `ancestors` / `descendants` null is all generations;
    `card_fields` replaces the whole list."""

    mode: TreeMode | None = None
    newer_on_top: bool | None = None
    family_sides: bool | None = None
    ancestors: Generations | None = None
    descendants: Generations | None = None
    card_fields: CardFields | None = Field(
        default=None, description="The whole new list; a repeated field is refused"
    )
    avatar_size: AvatarSize | None = None
    card_style: CardStyle | None = None
    minimap: bool | None = None
    generation_labels: bool | None = None
    relation_language: RelationLanguage | None = None


class HomePersonIn(StrictRequestModel):
    person_id: UUID


class HomePersonOut(StrictResponseModel):
    person: PersonSummaryOut | None


class TotalsOut(StrictResponseModel):
    people: int
    families: int
    events: int
    sources: int
    living: int
    generations: int = Field(description="People in the longest parent-to-child line")
    first_birth_year: int | None
    last_birth_year: int | None


class HomeSummaryOut(StrictResponseModel):
    person: PersonSummaryOut
    parents: int
    partners: int
    children: int


# ``date`` is also a field name on UpcomingOut, which shadows the type in its body.
Day = date


class UpcomingKind(StrEnum):
    BIRTHDAY = "birthday"
    BIRTH = "birth"
    ANNIVERSARY = "anniversary"
    DEATH = "death"


class UpcomingType(StrEnum):
    """The events whose dates come round."""

    BIRTH = "birth"
    MARRIAGE = "marriage"
    DEATH = "death"


class UpcomingPersonOut(StrictResponseModel):
    """What an upcoming date's row names of a person (a year's list holds thousands)."""

    id: UUID
    display_name: str = Field(description="Primary name: given, patronymic, surname, suffix")
    given: str | None
    call_name: str | None = Field(description="Goes by; short forms use it before given")
    surname: str | None
    birth_surname: str = Field(
        description="Surname of the first birth name in the primary's script; 'unknown' if none"
    )
    living: bool
    lifespan: str = Field(description="Years as the person's summary says them")
    portrait_url: str | None = Field(description="The portrait; null: the placeholder")


class UpcomingOut(StrictResponseModel):
    kind: UpcomingKind = Field(
        description="birthday: the living turn N; birth: the dead would be N; "
        "anniversary: a marriage N years ago; death: died N years ago"
    )
    event_id: UUID
    date: str = Field(description="The event's own date, as written")
    on: Day = Field(
        description="The day it comes round; for a month-only date the first of its month"
    )
    in_days: int = Field(
        description="Days from today to `on`: 0 today (and a month-only date this month), "
        "1 tomorrow"
    )
    month_only: bool = Field(
        description="A date with a month but no day (Approximate and month-only dates on): "
        "it comes round in `on`'s month, listed after the days"
    )
    approx: str | None = Field(
        description="abt. / est. / calc. for an approximate date (Approximate and month-only "
        "dates on); null for an exact one"
    )
    place: PlaceAtOut | None
    place_text: str | None
    years: int | None = Field(
        description="Years from the event to `on`; null on a dead person's birthday while "
        "Ages of the dead is off"
    )
    people: list[UpcomingPersonOut] = Field(description="The person, or a marriage's partners")
    ended: bool = Field(
        description="An anniversary of a marriage that ended in a divorce, annulment or separation"
    )


class UpcomingSettingsOut(StrictResponseModel):
    dead_ages: bool = Field(
        description="A dead person's birthday says how old they would be (on by default)"
    )
    inexact_dates: bool = Field(
        description="Approximate days count like exact ones and month-only dates by their "
        "month (off by default: exact days only); a year alone never counts"
    )
    birthdays: bool = Field(description="Birthdays count, the dead's too (on by default)")
    wedding_anniversaries: bool = Field(description="Wedding anniversaries count (on by default)")
    death_anniversaries: bool = Field(description="Death anniversaries count (on by default)")


class UpcomingSettingsPatch(StrictRequestModel):
    dead_ages: bool | None = None
    inexact_dates: bool | None = None
    birthdays: bool | None = None
    wedding_anniversaries: bool | None = None
    death_anniversaries: bool | None = None


class NameSettingsOut(StrictResponseModel):
    patronymics: bool = Field(
        description="The forms ask for a patronymic and tree cards can show it (on by "
        "default); off, a name with no patronymic gets no Patronymic field and the cards no "
        "patronymic line. The names and the display name are the same either way"
    )


class NameSettingsPatch(StrictRequestModel):
    patronymics: bool | None = None


class UpcomingPageOut(StrictResponseModel):
    today: date = Field(
        description="The day the list counts from: today in the time zone the X-Timezone "
        "header names (an IANA name such as Europe/Kyiv), UTC without one"
    )
    days: int = Field(description="The range asked for: today and the days after it")
    items: list[UpcomingOut] = Field(
        description="Each date once, at its next time. Soonest first, month-only dates after "
        "the days; on one day living birthdays first, then the oldest dates"
    )
    next_cursor: str | None
    has_more: bool
    total: int = Field(description="The dates in the range (of the types asked for that are on)")
    off_types: list[UpcomingType] = Field(
        description="The event types the archive's switches leave out of the list "
        "(Settings → Upcoming dates); all three: the archive has no upcoming dates at all"
    )


class RecentPersonOut(StrictResponseModel):
    person: PersonSummaryOut
    updated_at: datetime


class ResearchOut(StrictResponseModel):
    """Each counter is 0 while the archive has its research suggestion group off (`GET
    /api/research-settings`): parents (without_parents, missing_parents), birth
    (without_birth_date), death (without_death), sources (the unsourced_* counters,
    without_sources), conflicts (with_conflicts), duplicates (possible_duplicates), photo,
    names (names_to_add), sex (sex_unknown)."""

    without_parents: int = Field(description="People with no parent recorded at all")
    missing_parents: int = Field(
        description="People whose birth family lacks a parent: the count of "
        "`GET /api/people?missing_parents=true`"
    )
    without_birth_date: int = Field(
        description="People without a birth date: the count of `GET /api/people?research=birth`"
    )
    with_conflicts: int
    unsourced_facts: int = Field(
        description="Facts without a source: unsourced_events + unsourced_names"
    )
    unsourced_events: int = Field(description="Events without a citation")
    unsourced_names: int = Field(description="Names without a citation")
    unsourced_people: int = Field(
        description="People with a fact without a source: the count of "
        "`GET /api/people?unsourced=true`"
    )
    without_sources: int = Field(description="People with no citation at all (sourced false)")
    photo: int = Field(
        description="People with a Photo gap (the person's `photo` is not null): the count of "
        "`GET /api/people?research=photo`"
    )
    possible_duplicates: int = Field(
        description="People with a possible duplicate (a `duplicate` suggestion): the count of "
        "`GET /api/people?research=duplicates`"
    )
    without_death: int = Field(
        description="People not living with no death recorded (a `death` suggestion): the "
        "count of `GET /api/people?research=death`"
    )
    sex_unknown: int = Field(
        description="People whose sex is unknown and not answered Keep unknown (a `sex` "
        "suggestion): the count of `GET /api/people?research=sex`"
    )
    names_to_add: int = Field(
        description="People with a patronymic or a surname to add (a `patronymic` or "
        "`surname` suggestion): the count of `GET /api/people?research=names`"
    )


class CoverageOut(StrictResponseModel):
    generation: int = Field(description="1 parents, 2 grandparents, …")
    known: int
    of: int


class DashboardOut(StrictResponseModel):
    today: date = Field(
        description="The day ages count to: today in the time zone "
        "the X-Timezone header names (an IANA name such as Europe/Kyiv), UTC without one"
    )
    totals: TotalsOut
    home: HomeSummaryOut | None
    recent: list[RecentPersonOut]
    research: ResearchOut
    coverage: list[CoverageOut] = Field(description="Known ancestors of the home person")
