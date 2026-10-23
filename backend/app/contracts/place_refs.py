"""How an event, a source or a list shows a place (the place schemas proper
are in ``app.contracts.places``)."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal
from uuid import UUID

from inator_backend_kit import StrictResponseModel
from pydantic import Field

PLACE_NAMES_RULE = (
    "Names and jurisdictions valid on the day: a dated name beats an undated one, of dated ones "
    "the one whose range started last; in a gap between names the last one before it; a "
    "jurisdiction chain stops where none is recorded for the day"
)


SETTLEMENT_SUFFIX_RULE = (
    "When other settlements of the archive are or were called the same, the fewest places above"
    " it that none of them lies in all of follow, nearer ones first ('Oleksandrivka, Kirovohrad"
    " oblast'; with another one in another raion of that oblast too, 'Oleksandrivka,"
    " Oleksandrivka raion, Kirovohrad oblast'). A namesake that lies in all the same places"
    " cannot be told from it and is left out"
)


class PlaceType(StrEnum):
    COUNTRY = "country"
    REGION = "region"
    DISTRICT = "district"
    SETTLEMENT = "settlement"
    PARISH = "parish"
    BUILDING = "building"
    CEMETERY = "cemetery"
    OTHER = "other"


class PlaceAtOut(StrictResponseModel):
    """A place as of a record's date, and as it is called today."""

    id: UUID
    type: PlaceType
    name: str = Field(description="Its own name on the record's date: Sorochintsy")
    name_today: str = Field(description="Its own name today: Velyki Sorochyntsi")
    name_then: str = Field(
        description="With the places it lay in on the record's date (today's when the record "
        "has no date): Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia. " + PLACE_NAMES_RULE
    )
    name_now: str = Field(description="The same today: Velyki Sorochyntsi, Myrhorod raion, …")
    settlement: str = Field(
        description="What a one-line list shows: the settlement it lay in on the record's date,"
        " named then (a street or a church gives its village; a settlement itself; above"
        " settlement level or in none, its own name). " + SETTLEMENT_SUFFIX_RULE
    )


class PlaceRefOut(StrictResponseModel):
    """A place by its names today."""

    id: UUID
    type: PlaceType
    name: str = Field(description="Its own name today")
    full_name: str = Field(description="With the places it lies in today")


CITY_RULE = (
    "Where the person lived, else where they were born: of their residence events (their own"
    " and their families') a dated one beats an undated one, of dated ones the one whose stated"
    " date ends latest (an open end such as 'from 1990' reaches furthest; 'abt. 1990' ends with"
    " 1990), of undated ones the last in the person's event order; without a residence with a"
    " place, the preferred birth's place. The settlement is the nearest one up the place's jurisdiction chain on the"
    " event's date (a house or a parish gives its village), the place itself when the chain"
    " holds none"
)


class CityOut(StrictResponseModel):
    """The settlement a tree card and a People row name, as of the event it comes from."""

    name: str = Field(
        description="The settlement's name on the event's date (``settlement`` of a place"
        " ref: with the place above it when another settlement has the same name); for a"
        " free-text place the text before its first comma. " + PLACE_NAMES_RULE
    )
    place_id: UUID | None = Field(description="The settlement; null for a free-text place")
    source: Literal["residence", "birth"] = Field(
        description="Whether a residence or the birth gave it"
    )
