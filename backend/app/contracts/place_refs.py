"""How an event, a source or a list shows a place (the place schemas proper
are in ``app.contracts.places``)."""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from inator_backend_kit import StrictResponseModel
from pydantic import Field

PLACE_NAMES_RULE = (
    "Names and jurisdictions valid on the day: a dated name beats an undated one, of dated ones "
    "the one whose range started last; in a gap between names the last one before it; a "
    "jurisdiction chain stops where none is recorded for the day"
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


class PlaceRefOut(StrictResponseModel):
    """A place by its names today."""

    id: UUID
    type: PlaceType
    name: str = Field(description="Its own name today")
    full_name: str = Field(description="With the places it lies in today")
