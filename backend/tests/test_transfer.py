"""Transfer media and people between independent archives through the public API."""

import io

import pytest
from PIL import Image

from tests.family_support import member, name
from tests.gedcom_roundtrip import export
from tests.gedcom_support import imported
from tests.media_support import download, upload
from tests.test_missing_media import attach

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize("version", ["7.0", "5.5.1"])
@pytest.mark.parametrize("later", [False, True])
async def test_portrait_keeps_its_own_square(owner, api_database, stores, version, later):
    person = await owner.person(name("Ada", "Sample"))
    img = Image.new("RGB", (600, 200), "blue")
    img.paste("red", (0, 0, 200, 200))
    buffer = io.BytesIO()
    img.save(buffer, "PNG")
    status, media = await upload(owner, buffer.getvalue(), "group.png", kind="photo")
    assert status == 201
    area = {"x": 0.5, "y": 0, "w": 0.5, "h": 1}
    await owner.ok(
        "POST", f"/api/media/{media['id']}/links", {"person_id": person["id"], "region": area}
    )
    crop = {"x": 0.01, "y": 0.05, "w": 0.3, "h": 0.9}
    await owner.ok(
        "PUT", f"/api/people/{person['id']}/portrait", {"media_id": media["id"], "crop": crop}
    )

    data = await export(owner, version, with_media=not later)
    if later:
        interim = await member(api_database, "interim")
        assert (await imported(interim, api_database, stores, data))["status"] == "done"
        data = await export(interim, version, with_media=True)
    other = await member(api_database, "copy")
    done = await imported(other, api_database, stores, data, "export.zip")
    assert done["status"] == "done"
    if later:
        assert (await attach(other, "group.png", buffer.getvalue()))["attached"] == 1
    (item,) = (await other.ok("GET", "/api/people"))["items"]
    page = await other.ok("GET", f"/api/people/{item['id']}")
    status, _, body = await download(other, page["portrait_url"])
    assert status == 200
    square = Image.open(io.BytesIO(body)).convert("RGB")
    red, _, blue = square.getpixel((square.width // 2, square.height // 2))
    assert red > blue
    assert page["portrait"]["crop"] == crop
    photo = await other.ok("GET", f"/api/media/{page['portrait']['media_id']}")
    assert photo["links"][0]["region"] == area


@pytest.mark.parametrize("version", ["7.0", "5.5.1"])
async def test_zip_does_not_fill_another_persons_missing_file(owner, api_database, stores, version):
    from tests.gedcom_support import lines, photo
    from tests.test_undecided_photos import missing, paths, shown, upload_to

    data = lines(
        "0 @I1@ INDI",
        "1 NAME Adam /Sample/",
        "1 OBJE",
        "2 FILE media/portrait.jpg",
        "2 _PRIM Y",
        "1 OBJE",
        "2 FILE MEDIA/%70ortrait-2.jpg",
        "0 @I2@ INDI",
        "1 NAME Eva /Sample/",
        "1 OBJE",
        "2 FILE Two/portrait.jpg",
        "2 _PRIM Y",
    ).encode()
    await imported(owner, api_database, stores, data)
    eva = next(x for x in (await missing(owner))["items"] if x["path"].startswith("Two/"))
    assert (await upload_to(owner, eva["id"], "portrait.jpg", photo()))[0] == 200
    archive = await export(owner, version, with_media=True)
    other = await member(api_database, "copy")
    done = await imported(other, api_database, stores, archive, "export.zip")
    assert done["status"] == "done"
    assert await shown(other) == await shown(owner)
    assert await paths(other) == await paths(owner)


@pytest.mark.parametrize("version", ["7.0", "5.5.1"])
async def test_literal_escape_in_a_stored_name_cannot_claim_a_missing_path(
    owner, api_database, stores, version
):
    from tests.gedcom_support import lines, photo
    from tests.test_undecided_photos import paths, shown

    # The URL for a missing file with a literal "%20" in its name.
    data = lines(
        "0 @I1@ INDI",
        "1 NAME Adam /Sample/",
        "1 OBJE",
        "2 FILE media/a%2520b.jpg",
    ).encode()
    await imported(owner, api_database, stores, data)
    eva = await owner.person(name("Eva", "Sample"))
    status, _ = await upload(owner, photo(), "a%20b.jpg", kind="photo", person_id=eva["id"])
    assert status == 201

    archive = await export(owner, version, with_media=True)
    other = await member(api_database, "copy")
    assert (await imported(other, api_database, stores, archive, "export.zip"))["status"] == "done"
    assert await paths(other) == ["media/a%2520b.jpg"]
    people = await shown(other)
    assert not people["Adam"] and len(people["Eva"]) == 1


async def test_export_cannot_mix_both_sides_of_one_edit(owner, api_database, monkeypatch):
    import asyncio

    from app.application.exports.gedcom import snapshot
    from db.models import Person

    if api_database.engine.dialect.name != "postgresql":
        pytest.skip("Concurrent commit under PostgreSQL read committed")
    person = await owner.person(name("OldName"), biography="OldBio")
    read = snapshot._all
    edited = False

    async def edit_after_people(db, model, *args):
        nonlocal edited
        rows = await read(db, model, *args)
        if model is Person and not edited:
            edited = True
            await asyncio.wait_for(
                owner.ok(
                    "PATCH",
                    f"/api/people/{person['id']}",
                    {"biography": "NewBio", "names": [name("NewName")]},
                ),
                timeout=10,
            )
        return rows

    monkeypatch.setattr(snapshot, "_all", edit_after_people)
    text = (await export(owner)).decode()
    assert edited
    assert "OldBio" in text and "OldName" in text
    following = (await export(owner)).decode()
    assert "NewBio" in following and "NewName" in following
