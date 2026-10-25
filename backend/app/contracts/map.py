"""The Map page: places with coordinates, the photos on the map and the tile
server the map draws (``application.places.map``)."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from inator_backend_kit import StrictResponseModel
from pydantic import Field

from app.contracts.place_refs import PlaceRefOut


class MapTilesOut(StrictResponseModel):
    """The raster tile server, from the deployment's settings."""

    url: str = Field(
        description="An https URL template with {z}, {x} and {y} (MAP_TILE_URL; OpenStreetMap's"
        " standard tiles by default)"
    )
    attribution: str = Field(
        description="The credit the map always shows, plain text (MAP_TILE_ATTRIBUTION)"
    )


class MapPlaceOut(PlaceRefOut):
    """A pin: a place with coordinates, counting what happened at it and at the places
    inside it that have no coordinates of their own."""

    latitude: float
    longitude: float
    events: int = Field(description="Events at it (and its inner places without coordinates)")
    people: int = Field(description="People with such an event, each once")
    photos: int = Field(description="Photos linked to it or to those inner places")


class MapPhotoOut(StrictResponseModel):
    """A photo the map can show: where its own GPS says, else at its place's pin."""

    id: UUID
    title: str
    thumbnail_url: str
    latitude: float
    longitude: float
    source: Literal["gps", "place"] = Field(
        description="gps: from the photo's own EXIF; place: its place's pin"
    )
    place_id: UUID | None = Field(
        description="The pin its place stands at, whose sheet it opens; null when its place is"
        " on no pin (or it has none)"
    )


class MapOut(StrictResponseModel):
    tiles: MapTilesOut
    places: list[MapPlaceOut] = Field(description="By name")
    photos: list[MapPhotoOut]
    without_coordinates: int = Field(description="How many places have no coordinates of their own")
