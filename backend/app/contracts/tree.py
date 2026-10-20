"""Schemas of the tree window, the home person and the dashboard."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from inator_backend_kit import StrictRequestModel, StrictResponseModel
from pydantic import Field

from app.contracts.people import ChildRelation, FamilyKind, PersonSummaryOut
from app.contracts.place_refs import PlaceAtOut
from app.domain.graph import MAX_WINDOW, WINDOW_CAP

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


class TreePersonOut(PersonSummaryOut):
    generation: int = Field(description="Relative to the focus; negative for ancestors")


class TreeChildOut(StrictResponseModel):
    person_id: UUID
    relation1: ChildRelation
    relation2: ChildRelation
    position: int


class TreeFamilyOut(StrictResponseModel):
    id: UUID
    partner1_id: UUID | None
    partner2_id: UUID | None
    kind: FamilyKind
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
    missing_parents: list[MissingParentsOut]
    more_up: list[HiddenRelativesOut]
    more_down: list[HiddenRelativesOut]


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


class TreeSettingsPatch(StrictRequestModel):
    """Only the fields sent change; `ancestors` / `descendants` null is all generations."""

    mode: TreeMode | None = None
    newer_on_top: bool | None = None
    family_sides: bool | None = None
    ancestors: Generations | None = None
    descendants: Generations | None = None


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


class OnThisDayKind(StrEnum):
    BIRTH = "birth"
    BIRTHDAY = "birthday"
    ANNIVERSARY = "anniversary"


class OnThisDayOut(StrictResponseModel):
    kind: OnThisDayKind = Field(
        description="birth: would be N today (the dead); birthday: turns N (the living); "
        "anniversary: a marriage N years ago"
    )
    event_id: UUID
    date: str
    place: PlaceAtOut | None
    place_text: str | None
    years: int
    people: list[PersonSummaryOut]


class RecentPersonOut(StrictResponseModel):
    person: PersonSummaryOut
    updated_at: datetime


class ResearchOut(StrictResponseModel):
    without_parents: int = Field(description="People with no parent recorded at all")
    missing_parents: int = Field(
        description="People whose birth family lacks a parent: the count of "
        "`GET /api/people?missing_parents=true`"
    )
    without_birth_date: int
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


class CoverageOut(StrictResponseModel):
    generation: int = Field(description="1 parents, 2 grandparents, …")
    known: int
    of: int


class DashboardOut(StrictResponseModel):
    today: date = Field(
        description="The day On this day matched and ages count to: today in the time zone "
        "the X-Timezone header names (an IANA name such as Europe/Kyiv), UTC without one"
    )
    totals: TotalsOut
    home: HomeSummaryOut | None
    on_this_day: list[OnThisDayOut]
    recent: list[RecentPersonOut]
    research: ResearchOut
    coverage: list[CoverageOut] = Field(description="Known ancestors of the home person")
