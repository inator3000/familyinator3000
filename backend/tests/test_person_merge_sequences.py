"""A person merge keeps every piece of information through the operations that come
after it (audit 2, fix round a2): import → merge → attach the missing photos →
export. Each test follows one piece of information through such a sequence; SQLite
and, with ``INATOR_TEST_POSTGRES_URL``, PostgreSQL."""

from __future__ import annotations

import pytest

from tests.family_support import name, vital
from tests.gedcom_roundtrip import export
from tests.gedcom_support import imported, lines
from tests.media_support import image_bytes, upload
from tests.test_missing_media import attach, missing

pytestmark = pytest.mark.asyncio


def _bilyk_with_missing_photos() -> bytes:
    return lines(
        "0 @I1@ INDI", "1 NAME Taras /Bilyk/", "1 SEX M", "1 OBJE @M1@",
        "1 BIRT", "2 DATE 1901", "2 OBJE @M2@",
        "0 @I2@ INDI", "1 NAME Ivanna /Bilyk/", "1 SEX F",
        "0 @F1@ FAM", "1 HUSB @I1@", "1 WIFE @I2@", "1 OBJE @M3@",
        "0 @M1@ OBJE", "1 FILE photos/taras.jpg", "2 FORM jpg",
        "0 @M2@ OBJE", "1 FILE photos/birth-record.jpg", "2 FORM jpg",
        "0 @M3@ OBJE", "1 FILE photos/wedding.jpg", "2 FORM jpg",
    ).encode()  # fmt: skip


async def test_missing_photos_of_a_merged_person_attach_to_the_survivor(
    owner, api_database, stores
):
    # Audit 2 B-P2-5: the imported Taras (with three photos not in the upload: his own,
    # his birth's, his marriage's) is merged into Taras entered by hand, whose birth
    # 1901 and family with Ivanna are the same. Uploading the photos later puts each on
    # what stays: the survivor, his birth, his family.
    done = await imported(owner, api_database, stores, _bilyk_with_missing_photos())
    assert done["status"] == "done", done
    people = {p["display_name"]: p for p in (await owner.ok("GET", "/api/people"))["items"]}
    source, ivanna = people["Taras Bilyk"], people["Ivanna Bilyk"]
    target = await owner.person(name("Тарас", "Білик"), sex="male", birth=vital("1901"))
    family = await owner.ok(
        "POST", "/api/families", {"partner1_id": target["id"], "partner2_id": ivanna["id"]}
    )

    preview = await owner.ok(
        "POST", f"/api/people/{source['id']}/merge-preview", {"into": target["id"]}
    )
    merged = await owner.ok("POST", f"/api/people/{source['id']}/merge", {"into": target["id"]})
    assert merged["moves"] == preview["moves"]
    (birth,) = [e for e in merged["person"]["events"] if e["type"] == "birth"]

    # The list of missing files names what stays.
    listed = {item["path"]: item["targets"] for item in (await missing(owner))["items"]}
    assert [(t["kind"], t["id"]) for t in listed["photos/taras.jpg"]] == [("person", target["id"])]
    assert [(t["kind"], t["id"]) for t in listed["photos/birth-record.jpg"]] == [
        ("event", birth["id"])
    ]
    assert [(t["kind"], t["id"]) for t in listed["photos/wedding.jpg"]] == [
        ("family", family["id"])
    ]

    for file_name in ("taras.jpg", "birth-record.jpg", "wedding.jpg"):
        assert (await attach(owner, file_name))["attached"] == 1
    page = await owner.ok("GET", f"/api/people/{target['id']}")
    assert len(page["media"]) == 1
    event = await owner.ok("GET", f"/api/events/{birth['id']}")
    assert len(event["media"]) == 1
    joined = await owner.ok("GET", f"/api/families/{family['id']}")
    assert len(joined["media"]) == 1
    assert (await missing(owner))["total"] == 0
    # The preview said so: three links of missing files pass to what stays.
    assert preview["moves"]["missing_media"] == 3


async def test_a_missing_photo_of_both_merged_people_keeps_one_link_and_its_crop(
    owner, api_database, stores
):
    # The same missing file on both Olenas, cut on the second: after the merge the
    # survivor has it once, cut as the second said.
    data = lines(
        "0 @I1@ INDI", "1 NAME Olena /Savchuk/", "1 OBJE @O1@",
        "0 @I2@ INDI", "1 NAME Olena /Savchuk/", "1 OBJE @O1@",
        "2 CROP", "3 TOP 30", "3 LEFT 40", "3 HEIGHT 150", "3 WIDTH 100",
        "0 @O1@ OBJE", "1 FILE photos/olena.jpg", "2 FORM image/jpeg",
        version="7.0",
    ).encode()  # fmt: skip
    done = await imported(owner, api_database, stores, data, name="family.ged")
    assert done["status"] == "done", done
    first, second = sorted(
        (p for p in (await owner.ok("GET", "/api/people"))["items"]), key=lambda p: p["id"]
    )
    assert (await missing(owner))["link_total"] == 2
    merged = await owner.ok("POST", f"/api/people/{second['id']}/merge", {"into": first["id"]})
    listed = await missing(owner)
    assert listed["link_total"] == 1
    assert [t["id"] for t in listed["items"][0]["targets"]] == [first["id"]]
    assert merged["moves"]["missing_media"] == 1

    assert (await attach(owner, "olena.jpg"))["attached"] == 1
    (photo,) = (await owner.ok("GET", f"/api/people/{first['id']}"))["media"]
    region = photo["region"]
    assert region is not None
    # ``attach`` uploads a 200×200 picture: left 40, top 30 → 0.2, 0.15.
    assert (round(region["x"], 2), round(region["y"], 2)) == (0.2, 0.15)


def _olenas(*objects: tuple[str, ...], version: str = "7.0") -> bytes:
    rows = []
    for number, lines_ in enumerate(objects, start=1):
        rows += [f"0 @I{number}@ INDI", "1 NAME Olena /Savchuk/", *lines_]
    rows += ["0 @O1@ OBJE", "1 FILE photos/olena.jpg", "2 FORM image/jpeg"]
    rows += ["0 @O2@ OBJE", "1 FILE photos/olena-2.jpg", "2 FORM image/jpeg"]
    return lines(*rows, version=version).encode()


async def _imported_olenas(owner, api_database, stores, data: bytes) -> list[dict]:
    done = await imported(owner, api_database, stores, data)
    assert done["status"] == "done", done
    return sorted((await owner.ok("GET", "/api/people"))["items"], key=lambda p: p["id"])


async def test_the_survivor_keeps_its_own_crop_of_a_missing_photo_both_had(
    owner, api_database, stores
):
    # Both Olenas show the same missing file, each cut her own way; the first is merged
    # into the second: the upload cuts the survivor as she was cut, not as the other.
    first, second = await _imported_olenas(
        owner,
        api_database,
        stores,
        _olenas(
            ("1 OBJE @O1@", "2 CROP", "3 TOP 10", "3 LEFT 10", "3 HEIGHT 50", "3 WIDTH 50"),
            ("1 OBJE @O1@", "2 CROP", "3 TOP 30", "3 LEFT 40", "3 HEIGHT 150", "3 WIDTH 100"),
        ),
    )
    await owner.ok("POST", f"/api/people/{first['id']}/merge", {"into": second["id"]})
    assert (await attach(owner, "olena.jpg"))["attached"] == 1
    (photo,) = (await owner.ok("GET", f"/api/people/{second['id']}"))["media"]
    region = photo["region"]
    assert (round(region["x"], 2), round(region["y"], 2)) == (0.2, 0.15)


async def test_a_merged_person_s_primary_missing_photo_does_not_make_a_second_primary(
    owner, api_database, stores
):
    # Each Olena has her own missing photo marked primary (5.5.1 ``_PRIM Y``). The
    # survivor keeps hers as the primary one: her record is exported with one.
    first, second = await _imported_olenas(
        owner,
        api_database,
        stores,
        _olenas(("1 OBJE @O1@", "2 _PRIM Y"), ("1 OBJE @O2@", "2 _PRIM Y"), version="5.5.1"),
    )
    await owner.ok("POST", f"/api/people/{second['id']}/merge", {"into": first["id"]})
    text = (await export(owner, "5.5.1")).decode()
    (olena,) = [chunk for chunk in text.split("\n0 ") if "1 NAME Olena /Savchuk/" in chunk]
    assert olena.count("_PRIM Y") == 1, olena
    rows = olena.splitlines()
    # The primary is the survivor's own file.
    assert rows[rows.index("2 _PRIM Y") - 1] == "1 OBJE @O1@", olena


async def test_a_merged_person_s_primary_missing_photo_leaves_the_survivor_s_portrait_primary(
    owner, api_database, stores
):
    # The survivor's portrait is a photo uploaded in the app; the merged Olena has a
    # missing file marked primary. The export marks only the portrait's photo.
    first, second = await _imported_olenas(
        owner, api_database, stores, _olenas((), ("1 OBJE @O2@", "2 _PRIM Y"), version="5.5.1")
    )
    status, photo = await upload(
        owner, image_bytes(size=(400, 400)), "own.png", person_id=first["id"]
    )
    assert status == 201, photo
    await owner.ok(
        "PUT",
        f"/api/people/{first['id']}/portrait",
        {"media_id": photo["id"], "crop": {"x": 0, "y": 0, "w": 0.5, "h": 0.5}},
    )
    await owner.ok("POST", f"/api/people/{second['id']}/merge", {"into": first["id"]})
    text = (await export(owner, "5.5.1")).decode()
    (olena,) = [chunk for chunk in text.split("\n0 ") if "1 NAME Olena /Savchuk/" in chunk]
    rows = olena.splitlines()
    assert olena.count("_PRIM Y") == 1, olena
    assert rows[rows.index("2 _PRIM Y") - 1] != "1 OBJE @O2@", olena


async def test_a_merge_while_a_missing_photo_uploads_still_lands_it_on_the_survivor(
    owner, api_database, stores, monkeypatch
):
    # The upload writes the files first and links them afterwards; a merge that
    # commits in between must not leave the photo on nobody.
    first, second = await _imported_olenas(
        owner, api_database, stores, _olenas(("1 OBJE @O1@",), ("1 OBJE @O2@",))
    )
    from app.application.imports import missing as missing_module

    original = missing_module.store_then_commit

    async def merge_in_between(store_, workspace_id, files, commit, *args):
        async def merged_then_commit(check):
            await owner.ok("POST", f"/api/people/{second['id']}/merge", {"into": first["id"]})
            return await commit(check)

        return await original(store_, workspace_id, files, merged_then_commit, *args)

    monkeypatch.setattr(missing_module, "store_then_commit", merge_in_between)
    assert (await attach(owner, "olena-2.jpg"))["attached"] == 1
    monkeypatch.setattr(missing_module, "store_then_commit", original)
    page = await owner.ok("GET", f"/api/people/{first['id']}")
    assert len(page["media"]) == 1
