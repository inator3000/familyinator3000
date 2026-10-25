from __future__ import annotations

from fastapi import APIRouter, Depends
from inator_backend_kit.context import OperationContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.places import map as place_map
from app.application.places.map import MapTiles
from app.contracts.map import MapOut
from app.transport.dependencies import get_db, get_family_context, get_map_tiles

router = APIRouter(tags=["map"])


@router.get("/map/places", response_model=MapOut)
async def map_places(
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    tiles: MapTiles = Depends(get_map_tiles),
) -> MapOut:
    """The places with coordinates, with their counts; the photos the map can show (by
    their own GPS or their place); how many places have no coordinates; the tile server."""

    return await place_map.map_places(workspace, db, tiles)
