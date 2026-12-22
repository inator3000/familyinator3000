"""A place named first without coordinates and later with MAP/LATI/LONG gets those
coordinates: its pin shows on the map and the export writes them back. The
file's first mention resolves which place it is; the coordinates fill in whenever they come."""

from __future__ import annotations

import pytest

from tests.family_support import member
from tests.gedcom_roundtrip import export
from tests.gedcom_support import imported, lines, run_worker
from tests.test_close_family import join

pytestmark = pytest.mark.asyncio


def _file(version: str) -> bytes:
    return lines(
        "0 @I1@ INDI",
        "1 NAME Остап /Кравець/",
        "1 BIRT",
        "2 DATE 1900",
        "2 PLAC Збараж",
        "0 @I2@ INDI",
        "1 NAME Ярина /Кравець/",
        "1 BIRT",
        "2 DATE 1901",
        "2 PLAC Збараж",
        "3 MAP",
        "4 LATI N49.66",
        "4 LONG E25.78",
        version=version,
    ).encode()


@pytest.mark.parametrize("version", ["5.5.1", "7.0"])
async def test_coordinates_on_a_later_mention_of_a_place_are_kept(
    owner, api_database, stores, version
) -> None:
    job = await imported(owner, api_database, stores, _file(version))
    assert job["status"] == "done"
    (place,) = (await owner.ok("GET", "/api/places"))["items"]
    page = await owner.ok("GET", f"/api/places/{place['id']}")
    assert (page["latitude"], page["longitude"]) == (49.66, 25.78)
    pins = (await owner.ok("GET", "/api/map/places"))["places"]
    assert [pin["id"] for pin in pins] == [place["id"]]
    text = (await export(owner, version)).decode()
    assert "LATI N49.66" in text
    assert "LONG E25.78" in text


async def test_an_archive_place_given_them_later_loses_them_again_on_undo(
    owner, api_database, stores
) -> None:
    """A place already in the archive, without coordinates: the file's later mention gives
    them, and that is on record, so undoing the import takes them away again."""

    made = await owner.ok("POST", "/api/places", {"names": [{"name": "Збараж"}]})
    job = await imported(owner, api_database, stores, _file("5.5.1"))
    page = await owner.ok("GET", f"/api/places/{made['id']}")
    assert (page["latitude"], page["longitude"]) == (49.66, 25.78)

    await owner.ok("POST", f"/api/imports/{job['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])
    page = await owner.ok("GET", f"/api/places/{made['id']}")
    assert (page["latitude"], page["longitude"]) == (None, None)


async def test_a_form_opened_before_an_import_or_its_undo_does_not_write_coordinates_over_it(
    owner, api_database, stores
) -> None:
    """The place form shows the coordinates, so both are changes of what it shows; neither is
    an edit by hand, so the import can still be undone."""

    made = await owner.ok("POST", "/api/places", {"names": [{"name": "Збараж"}]})
    path = f"/api/places/{made['id']}"
    job = await imported(owner, api_database, stores, _file("5.5.1"))
    typed = {"latitude": 49.0, "longitude": 25.0}
    refused = await owner.refused("PATCH", path, {**typed, "seen_version": made["version"]})
    assert refused[:2] == (409, "record_changed")
    assert refused[2]["changed_by_you"] is True

    filled = await owner.ok("GET", path)
    # Undone by another member: the refusal names them, not whoever imported.
    bob = await join(api_database, owner, await member(api_database, "bob"), role="editor")
    await bob.ok("POST", f"/api/imports/{job['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])
    shown = {key: filled[key] for key in ("latitude", "longitude")}
    refused = await owner.refused("PATCH", path, {**shown, "seen_version": filled["version"]})
    assert refused[:2] == (409, "record_changed")
    assert refused[2]["changed_by"] == (await bob.ok("GET", "/api/auth/me"))["username"]
    page = await owner.ok("GET", path)
    assert (page["latitude"], page["longitude"]) == (None, None)


async def test_coordinates_a_member_corrected_since_stay_when_the_import_is_undone(
    owner, api_database, stores
) -> None:
    made = await owner.ok("POST", "/api/places", {"names": [{"name": "Збараж"}]})
    job = await imported(owner, api_database, stores, _file("5.5.1"))
    corrected = {"latitude": 49.6636, "longitude": 25.7778}
    await owner.ok("PATCH", f"/api/places/{made['id']}", corrected)

    await owner.ok("POST", f"/api/imports/{job['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])
    page = await owner.ok("GET", f"/api/places/{made['id']}")
    assert {key: page[key] for key in corrected} == corrected
    assert (await owner.ok("GET", "/api/people"))["total"] == 0
