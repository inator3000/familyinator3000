"""Request and response schemas of places, their names and jurisdictions."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID

from inator_backend_kit import (
    StrictRequestModel,
    StrictResponseModel,
    bounded_collection,
    bounded_string,
    normalize_optional_string,
)
from pydantic import BeforeValidator, Field, field_validator, model_validator

from app.contracts.dates import DateIn, DateOut
from app.contracts.events import EventOut
from app.contracts.people import MergeText, PersonRefOut, PersonSummaryOut
from app.contracts.place_refs import PLACE_NAMES_RULE, PlaceRefOut, PlaceType
from app.contracts.sources import SourceRefOut
from app.contracts.versions import RecordVersion, SeenVersion


class PlaceSort(StrEnum):
    NAME = "name"
    PEOPLE = "people"


class PlaceCoordinates(StrEnum):
    """With or without its own latitude and longitude (the Map shows those with them)."""

    WITH = "with"
    WITHOUT = "without"


def _blank_to_none(value: object) -> object:
    return normalize_optional_string(value) if isinstance(value, str) else value


PlaceNameText = Annotated[
    str, bounded_string(min_length=1, max_length=500, strip_whitespace=True, single_line=True)
]
Lang = Annotated[
    Annotated[
        str, bounded_string(min_length=1, max_length=16, strip_whitespace=True, single_line=True)
    ]
    | None,
    BeforeValidator(_blank_to_none),
]
Note = Annotated[
    Annotated[str, bounded_string(max_length=20_000)] | None, BeforeValidator(_blank_to_none)
]
Latitude = Annotated[float | None, Field(ge=-90, le=90)]
Longitude = Annotated[float | None, Field(ge=-180, le=180)]

VALID_RULE = (
    "When it held, a date like an event's: 'TO 1919' (until), 'FROM 1923' (since), "
    "'FROM 1919 TO 1925', '1921'; none: always"
)


class PlaceNameIn(StrictRequestModel):
    name: PlaceNameText = Field(description="Velyki Sorochyntsi, Сорочинцы, Poltava gubernia")
    lang: Lang = Field(default=None, description="uk, ru, pl, … (optional)")
    valid: DateIn | None = Field(default=None, description=VALID_RULE)


class PlaceParentIn(StrictRequestModel):
    parent_id: UUID = Field(description="The place it lay in")
    valid: DateIn | None = Field(default=None, description=VALID_RULE)


PlaceNames = Annotated[list[PlaceNameIn], bounded_collection(min_length=1, max_length=50)]
PlaceParents = Annotated[list[PlaceParentIn], bounded_collection(max_length=20)]


class PlaceCreate(StrictRequestModel):
    type: PlaceType = PlaceType.SETTLEMENT
    names: PlaceNames = Field(description="In order; of two valid on a day the first listed wins")
    parents: PlaceParents = Field(
        default_factory=list, description="The places it lay in over time; no cycles"
    )
    latitude: Latitude = None
    longitude: Longitude = None
    note: Note = None

    @model_validator(mode="after")
    def _coordinates_pair(self) -> Self:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("send both latitude and longitude, or neither")
        return self


class PlacePatch(StrictRequestModel):
    """Only the fields sent change; ``names`` and ``parents`` are whole lists."""

    type: PlaceType | None = None
    names: PlaceNames | None = None
    parents: PlaceParents | None = None
    latitude: Latitude = None
    longitude: Longitude = None
    note: Note = None
    seen_version: SeenVersion = None

    @field_validator("type", "names", "parents")
    @classmethod
    def _required_fields_are_not_cleared(cls, value: object) -> object:
        if value is None:
            raise ValueError("cannot be null")
        return value

    @model_validator(mode="after")
    def _coordinates_pair(self) -> Self:
        sent = self.model_fields_set
        if ("latitude" in sent) != ("longitude" in sent) or (
            (self.latitude is None) != (self.longitude is None)
        ):
            raise ValueError("send both latitude and longitude, or neither")
        return self


class PlaceMergeIn(StrictRequestModel):
    into: UUID = Field(description="The place that stays")


class PlaceSummaryOut(PlaceRefOut):
    other_names: list[str] = Field(
        description="Its other names (earlier, later or in other languages), by time"
    )
    events: int = Field(description="Events here")
    people: int = Field(description="People with an event here (principals)")
    children: int = Field(description="Places that lie or lay in it")


class PlacePageOut(StrictResponseModel):
    items: list[PlaceSummaryOut]
    next_cursor: str | None
    has_more: bool
    total: int


class PlaceNameOut(StrictResponseModel):
    name: str
    lang: str | None
    position: int
    valid: DateOut | None
    current: bool = Field(description="The name today")


class PlaceParentOut(StrictResponseModel):
    parent: PlaceRefOut
    position: int
    valid: DateOut | None
    current: bool = Field(description="It lies in this place today")
    name_then: str = Field(
        description="The parent with its own jurisdiction as it was at the start of the range "
        "(at its end when it has no start, today's when it has neither): Myrhorod uyezd, "
        "Poltava gubernia"
    )


class PlaceChildOut(StrictResponseModel):
    place: PlaceRefOut
    valid: DateOut | None
    current: bool


class PlaceEventOut(EventOut):
    role: str = Field(description="The person's part; principal for a family's event")


class PlaceDatedEventOut(EventOut):
    people: list[PersonRefOut] = Field(
        description="Whom it is about: its principals, both partners for a family's event"
    )


class PlacePersonOut(StrictResponseModel):
    person: PersonSummaryOut
    events: list[PlaceEventOut] = Field(description="By date")


class PlacePeoplePart(StrEnum):
    ALL = "all"
    BORN = "born"
    MARRIED = "married"
    DIED = "died"


class PlaceEventPageOut(StrictResponseModel):
    items: list[PlaceDatedEventOut]
    next_cursor: str | None
    has_more: bool


class PlacePeoplePageOut(StrictResponseModel):
    items: list[PlacePersonOut]
    next_cursor: str | None
    has_more: bool


class PlaceOut(PlaceSummaryOut):
    """A place's page. Events "here" include those at places inside it.

    The lists of what happened here hold their first 50 rows; where there are more, the
    list's cursor asks for the next ones: ``events_cursor`` at ``/places/{id}/events``, the
    others at ``/places/{id}/people`` (with their ``part``)."""

    latitude: float | None
    longitude: float | None
    note: str | None
    names: list[PlaceNameOut] = Field(description="Over time: undated first, then by start")
    parents: list[PlaceParentOut] = Field(
        description="Jurisdictions over time, by start. " + PLACE_NAMES_RULE
    )
    child_places: list[PlaceChildOut]
    people_here: list[PlacePersonOut] = Field(
        description="Events here (and at places inside it) by person, people by name"
    )
    events_here: list[PlaceDatedEventOut] = Field(
        description="The same events, each once, by date (undated ones last, in the order they"
        " were recorded)"
    )
    born_here: list[PersonSummaryOut]
    married_here: list[PersonSummaryOut]
    died_here: list[PersonSummaryOut]
    events_cursor: str | None = Field(description="The rest of events_here; null: all shown")
    people_cursor: str | None = Field(description="The rest of people_here (part=all)")
    born_cursor: str | None = Field(description="The rest of born_here (part=born)")
    married_cursor: str | None = Field(description="The rest of married_here (part=married)")
    died_cursor: str | None = Field(description="The rest of died_here (part=died)")
    sources: list[SourceRefOut] = Field(description="Sources made here")
    created_at: datetime
    version: RecordVersion
    updated_at: datetime


class PlaceDeletedOut(StrictResponseModel):
    ok: bool


class PlaceMergeCoordinates(StrEnum):
    NONE = "none"
    KEPT = "kept"
    TAKEN = "taken"
    SAME = "same"
    CONFLICT = "conflict"


class PlaceMergedOut(PlaceOut):
    """The place that stays, after the merge (the preview: as it would be), and what moved."""

    moved_names: int
    moved_parents: int = Field(description="Jurisdictions: places it lay in")
    moved_events: int = Field(description="Events at the place itself, not at places inside it")
    moved_sources: int
    moved_media: int
    moved_children: int = Field(description="Places that lie or lay in it")
    kept_once: int = Field(
        description="Names, jurisdictions and places inside that both had, for the same time"
    )
    note_result: MergeText = Field(
        description="joined: the merged place's note follows the other's; taken: the place that "
        "stays had none; kept: the merged place had none, or the same one"
    )
    coordinates_result: PlaceMergeCoordinates = Field(
        description="taken: the place that stays had none; conflict: both have their own and "
        "they differ, the merged place's are dropped; same: both have the same; kept: the "
        "merged place had none"
    )
