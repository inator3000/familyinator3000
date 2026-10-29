"""``GET /api/map/places``: the pins (places with coordinates) and what counts at
each, inner places without coordinates counted at their pin, the photos the map
shows (own GPS or the place's pin), the places without coordinates, the tile
server from the settings, and who may read it. SQLite and PostgreSQL."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from uuid import UUID

import pytest

from db.models import WorkspaceMembership
from tests.app_http import app_request
from tests.family_support import Member, member, name
from tests.media_support import PDF, gps_jpeg, image_bytes, upload

pytestmark = pytest.mark.asyncio

BACKEND = Path(__file__).resolve().parents[1]


async def place(alice: Member, text: str, type="settlement", parent=None, at=None) -> dict:
    coordinates = {"latitude": at[0], "longitude": at[1]} if at else {}
    return await alice.ok(
        "POST",
        "/api/places",
        {
            "type": type,
            "names": [{"name": text}],
            "parents": [{"parent_id": parent["id"]}] if parent else [],
            **coordinates,
        },
    )


async def event(alice: Member, kind: str, where: dict, *people: dict) -> dict:
    return await alice.ok(
        "POST",
        "/api/events",
        {
            "type": kind,
            "place_id": where["id"],
            "participants": [{"person_id": person["id"]} for person in people],
        },
    )


async def photo(alice: Member, data: bytes, where: dict | None = None, kind="photo") -> str:
    fields = {"kind": kind, **({"place_id": where["id"]} if where else {})}
    status, item = await upload(alice, data, "photo.jpg", **fields)
    assert status == 201, item
    return item["id"]


async def archive(alice: Member) -> dict:
    """A region without coordinates; Verbivka in it with coordinates and its
    cemetery without; Kyiv and a church in it, both with their own; Lviv
    without any. Events and photos at each."""

    region = await place(alice, "Poltava oblast", "region")
    verbivka = await place(alice, "Verbivka", parent=region, at=(49.61, 34.21))
    cemetery = await place(alice, "Verbivka cemetery", "cemetery", parent=verbivka)
    kyiv = await place(alice, "Kyiv", at=(50.45, 30.5235))
    church = await place(
        alice, "St Andrew's Church", "building", parent=kyiv, at=(50.4590, 30.5175)
    )
    lviv = await place(alice, "Lviv")
    olena = await alice.person(name("Олена", "Гриценко"))
    stepan = await alice.person(name("Степан", "Гриценко"))
    ivan = await alice.person(name("Іван", "Гриценко"))
    await event(alice, "birth", verbivka, olena)
    await event(alice, "burial", cemetery, stepan)
    await event(alice, "residence", verbivka, olena)
    await event(alice, "birth", kyiv, ivan)
    await event(alice, "residence", church, olena)
    await event(alice, "residence", region, ivan)
    await event(alice, "residence", lviv, stepan)
    photos = {
        "cemetery": await photo(alice, image_bytes(fmt="JPEG"), cemetery),
        "church": await photo(alice, image_bytes(fmt="JPEG"), church),
        "kyiv_gps": await photo(alice, gps_jpeg(latitude=(50.0, 26.0, 0.0)), kyiv),
        "gps_only": await photo(alice, gps_jpeg(latitude_ref="S")),
        "lviv": await photo(alice, image_bytes(fmt="JPEG"), lviv),
        "plain": await photo(alice, image_bytes(fmt="JPEG")),
        "scan": await photo(alice, image_bytes(fmt="JPEG"), kyiv, kind="scan"),
        "letter": await photo(alice, PDF, kyiv, kind="document"),
    }
    places = {"verbivka": verbivka, "kyiv": kyiv, "church": church, "region": region}
    return {"places": {k: v["id"] for k, v in places.items()}, "photos": photos}


async def test_pins_count_their_inner_places_and_photos_stand_where_they_were_taken(
    owner, api_database, stores
):
    made = await archive(owner)
    ids, photo_ids = made["places"], made["photos"]
    body = await owner.ok("GET", "/api/map/places")

    pins = {item["id"]: item for item in body["places"]}
    assert set(pins) == {ids["verbivka"], ids["kyiv"], ids["church"]}
    assert [item["name"] for item in body["places"]] == ["Kyiv", "St Andrew's Church", "Verbivka"]
    # A pin counts as its place page does: Verbivka its cemetery's burial, Kyiv its church's
    # residence even though the church has a pin of its own. The region and Lviv are on no pin.
    verbivka, kyiv, church = pins[ids["verbivka"]], pins[ids["kyiv"]], pins[ids["church"]]
    assert (verbivka["events"], verbivka["people"], verbivka["photos"]) == (3, 2, 1)
    assert (kyiv["events"], kyiv["people"], kyiv["photos"]) == (2, 2, 2)
    assert (church["events"], church["people"], church["photos"]) == (1, 1, 1)
    # The sheet a pin opens is its place page: the same numbers there.
    for pin in pins.values():
        page = await owner.ok("GET", f"/api/places/{pin['id']}")
        assert (len(page["events_here"]), len(page["people_here"])) == (
            pin["events"],
            pin["people"],
        )
        photos_there = await owner.ok(
            "GET", "/api/media", place_id=pin["id"], place_inside="true", kind="photo"
        )
        assert photos_there["total"] == pin["photos"], pin["name"]
    assert (verbivka["latitude"], verbivka["longitude"]) == (49.61, 34.21)
    assert verbivka["full_name"] == "Verbivka, Poltava oblast"
    assert body["without_coordinates"] == 3  # the region, the cemetery, Lviv

    photos = {UUID(item["id"]): item for item in body["photos"]}
    # Photos only (no scan, no document); one linked to no pin and without GPS stays off.
    assert set(photos) == {
        UUID(photo_ids[k]) for k in ("cemetery", "church", "kyiv_gps", "gps_only")
    }
    at_church = photos[UUID(photo_ids["church"])]
    assert (at_church["source"], at_church["place_id"]) == ("place", ids["church"])
    at_cemetery = photos[UUID(photo_ids["cemetery"])]
    assert (at_cemetery["source"], at_cemetery["place_id"]) == ("place", ids["verbivka"])
    assert (at_cemetery["latitude"], at_cemetery["longitude"]) == (49.61, 34.21)
    in_kyiv = photos[UUID(photo_ids["kyiv_gps"])]
    assert (in_kyiv["source"], in_kyiv["place_id"]) == ("gps", ids["kyiv"])
    assert in_kyiv["latitude"] == pytest.approx(50.4333333, abs=1e-6)
    gps_only = photos[UUID(photo_ids["gps_only"])]
    assert (gps_only["source"], gps_only["place_id"]) == ("gps", None)
    assert gps_only["latitude"] == pytest.approx(-50.45, abs=1e-6)
    assert gps_only["thumbnail_url"] == f"/api/media/{photo_ids['gps_only']}/thumbnail"


async def test_the_tiles_come_from_the_settings(owner, api_database):
    body = await owner.ok("GET", "/api/map/places")
    assert body["tiles"] == {
        "url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "attribution": "© OpenStreetMap contributors",
    }
    assert (body["places"], body["photos"], body["without_coordinates"]) == ([], [], 0)

    from app.application.places.map import MapTiles
    from app.main import app
    from app.transport.dependencies import get_map_tiles

    app.dependency_overrides[get_map_tiles] = lambda: MapTiles(
        url="https://tiles.example.org/{z}/{x}/{y}.png?key=k",
        attribution="© Example, © OpenStreetMap contributors",
    )
    try:
        body = await owner.ok("GET", "/api/map/places")
    finally:
        app.dependency_overrides.pop(get_map_tiles, None)
    assert body["tiles"]["url"] == "https://tiles.example.org/{z}/{x}/{y}.png?key=k"
    assert body["tiles"]["attribution"] == "© Example, © OpenStreetMap contributors"


async def _start(url: str) -> tuple[int, str]:
    """Import the config as the app's start does, with this MAP_TILE_URL."""

    env = {
        **os.environ,
        "DATABASE_URL": "sqlite+aiosqlite:///unused.db",
        "MAP_TILE_URL": url,
    }
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        "import app.config",
        cwd=BACKEND,
        env=env,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    _out, err = await process.communicate()
    return process.returncode, err.decode()


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        # The CSP loads https: images only.
        ("http://tile.example.org/{z}/{x}/{y}.png", "it is not https://"),
        ("tile.openstreetmap.org/{z}/{x}/{y}.png", "it is not https://"),
        ("https://tile.example.org/{z}/{x}.png", "{y} missing"),
        # A field Leaflet cannot fill throws while the map draws (audit D-P2-1).
        ("https://tiles.example.test/{z}/{x}/{y}/{token}.png", "'{token}'"),
        ("https://tiles.example.test/{z}/{x}/{y}.png?v={ver", "'{ver'"),
        ("https://tiles.example.test/{z}/{x}/{y}}.png", "'}'"),
        # Only the five fields: Leaflet's TMS {-y} is refused too.
        ("https://tiles.example.test/{z}/{x}/{-y}.png", "'{-y}'"),
        ("https:///{z}/{x}/{y}.png", "it names no host"),
        ("https://tiles example.test/{z}/{x}/{y}.png", "it names no host"),
        ("https://tiles.example.test:99999/{z}/{x}/{y}.png", "it is not a URL"),
        ("https://me:secret@tiles.example.test/{z}/{x}/{y}.png", "user name or password"),
    ],
)
async def test_a_tile_url_the_map_cannot_use_stops_the_start(url, reason):
    code, err = await _start(url)
    assert code != 0
    assert "MAP_TILE_URL is unusable: " in err
    assert reason in err


@pytest.mark.parametrize(
    "url",
    [
        "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "https://{s}.tile.example.org/{z}/{x}/{y}{r}.png",
        "https://tiles.example.org:8443/styles/basic/{z}/{x}/{y}.png?key=k&lang=uk",
        "https://[2001:db8::1]/{z}/{x}/{y}.png",
        "https://тайли.укр/{z}/{x}/{y}.png",
    ],
)
async def test_a_tile_url_the_map_can_use_starts(url):
    assert await _start(url) == (0, "")


async def test_viewers_read_it_and_other_archives_never_see_it(owner, api_database, stores):
    made = await archive(owner)
    bob = await member(api_database, "bob")
    # Bob's own archive: an empty map.
    theirs = await bob.ok("GET", "/api/map/places")
    assert (theirs["places"], theirs["photos"], theirs["without_coordinates"]) == ([], [], 0)

    space = (await owner.ok("GET", "/api/auth/me"))["default_workspace_id"]
    bob_id = (await bob.ok("GET", "/api/auth/me"))["id"]
    async with api_database.session_factory() as db:
        db.add(WorkspaceMembership(workspace_id=UUID(space), user_id=UUID(bob_id), role="viewer"))
        await db.commit()
    status, body, _cookies = await app_request(
        "GET",
        "/api/map/places",
        headers={"authorization": f"Bearer {bob.token}", "x-workspace-id": space},
        client_host=bob.host,
    )
    assert status == 200
    assert {item["id"] for item in body["places"]} == set(made["places"].values()) - {
        made["places"]["region"]
    }

    status, _body, _cookies = await app_request("GET", "/api/map/places", client_host="anon")
    assert status == 401
