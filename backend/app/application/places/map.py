"""The Map page: the places that have coordinates, what happened at each, and
the photos that can stand on the map.

A place with coordinates is a pin. Its counts are its place page's: itself
and every place inside it (a village counts its cemetery, a city its
church, even when the church has a pin of its own), so the pin and the sheet
it opens agree. A place without coordinates is drawn at the smallest pinned
place it lies in; one that lies in none is not on the map and only counted
(``without_coordinates``). A photo stands where its own EXIF GPS says
(``media.latitude``), else at its place's pin; it opens that pin's place.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import clock
from app.application.archive import store
from app.application.archive.places import PlaceIndex, load_places
from app.application.places.queries import load_usage
from app.contracts.map import MapOut
from db.models import Media


@dataclass(frozen=True, slots=True)
class MapTiles:
    """The raster tile server the browsers load, from the deployment's settings."""

    url: str
    attribution: str


def _owners(index: PlaceIndex) -> dict[UUID, UUID]:
    """Each place's pin: itself when it has coordinates, else the smallest
    place with coordinates it lies or lay in (fewest places inside wins)."""

    pinned = [
        place_id
        for place_id, row in index.rows.items()
        if row.latitude is not None and row.longitude is not None
    ]
    inside = {place_id: index.within(place_id) for place_id in pinned}
    owner: dict[UUID, UUID] = {}
    for place_id in sorted(pinned, key=lambda p: (-len(inside[p]), str(p))):
        for inner in inside[place_id]:
            owner[inner] = place_id
    for place_id in pinned:
        owner[place_id] = place_id
    return owner


async def map_places(workspace: OperationContext, db: AsyncSession, tiles: MapTiles) -> MapOut:
    workspace_id = workspace.workspace_id
    index = await load_places(db, workspace_id, clock.today())
    usage = await load_usage(db, workspace_id)
    graph = (await store.load_graph(db, workspace_id)).graph
    owner = _owners(index)
    pins = sorted(set(owner.values()), key=str)
    inside = {pin: index.within(pin) for pin in pins}
    linked: dict[UUID, int] = {}
    photos = []
    rows = await db.execute(
        select(Media.id, Media.title, Media.place_id, Media.latitude, Media.longitude)
        .where(
            Media.workspace_id == workspace_id,
            Media.kind == "photo",
            Media.content_type.like("image/%"),
            or_(Media.latitude.is_not(None), Media.place_id.is_not(None)),
        )
        .order_by(Media.id)
    )
    for media_id, title, place_id, latitude, longitude in rows:
        if place_id is not None:
            linked[place_id] = linked.get(place_id, 0) + 1
        pin = owner.get(place_id) if place_id is not None else None
        if latitude is not None and longitude is not None:
            point, source = (latitude, longitude), "gps"
        elif pin is not None:
            place = index.rows[pin]
            point, source = (place.latitude, place.longitude), "place"
        else:
            continue
        photos.append(
            {
                "id": media_id,
                "title": title,
                "thumbnail_url": f"/api/media/{media_id}/thumbnail",
                "latitude": point[0],
                "longitude": point[1],
                "source": source,
                "place_id": pin,
            }
        )
    places = []
    for pin in pins:
        events, people = usage.counts(inside[pin], graph)
        row = index.rows[pin]
        places.append(
            {
                **index.ref(pin),
                "latitude": row.latitude,
                "longitude": row.longitude,
                "events": events,
                "people": people,
                "photos": sum(linked.get(place_id, 0) for place_id in inside[pin]),
            }
        )
    places.sort(key=lambda item: (item["name"].casefold(), str(item["id"])))
    without = sum(1 for row in index.rows.values() if row.latitude is None or row.longitude is None)
    return MapOut.model_validate(
        {
            "tiles": {"url": tiles.url, "attribution": tiles.attribution},
            "places": places,
            "photos": photos,
            "without_coordinates": without,
        }
    )
