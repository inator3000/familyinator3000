"""What a merge of two people keeps of each: the smaller facts (sex, the Living answer, the
preferred claim, a photo's region, the portrait, a joined family's kind and note), and what
the preview says the other record loses."""

from __future__ import annotations

import pytest

from tests.family_support import Member, member, name, vital
from tests.gedcom_support import imported, lines, photo, run_worker, zipped
from tests.media_support import download, image_bytes, upload
from tests.test_person_merge import _merge, file_store  # noqa: F401

pytestmark = pytest.mark.asyncio


async def pair(alice: Member, source=None, target=None, *, source_name=None, target_name=None):
    a = await alice.person(source_name or name("Іван", "Коваленко"), **(source or {}))
    b = await alice.person(target_name or name("Іван", "Коваленко"), **(target or {}))
    return a, b


async def couple(alice: Member, partner1: dict, partner2: dict, kind: str) -> dict:
    return await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": partner1["id"], "partner2_id": partner2["id"], "kind": kind},
    )


async def test_sex_and_the_living_answer_fill_what_the_survivor_lacks(api_database):
    alice = await member(api_database, "alice")
    a, b = await pair(alice, {"sex": "male", "living_override": False}, {"sex": "unknown"})
    await _merge(alice, a["id"], b["id"])
    kept = await alice.ok("GET", f"/api/people/{b['id']}")
    assert (kept["sex"], kept["living_override"]) == ("male", False)


async def test_the_survivors_preferred_birth_stays_preferred(api_database):
    alice = await member(api_database, "alice")
    a, b = await pair(alice, {"birth": vital("1890")}, {"birth": vital("1891")})
    await _merge(alice, a["id"], b["id"])
    kept = await alice.ok("GET", f"/api/people/{b['id']}")
    preferred = [e for e in kept["events"] if e["type"] == "birth" and e["preferred"]]
    assert [e["date"]["display"] for e in preferred] == ["1891"]


async def test_a_shared_photo_keeps_the_region_and_the_portrait(api_database, file_store):  # noqa: F811
    alice = await member(api_database, "alice")
    a, b = await pair(alice)
    status, media = await upload(
        alice, image_bytes(size=(400, 400)), "both.png", kind="photo", person_id=a["id"]
    )
    assert status == 201, media
    region = {"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.5}
    link = next(row for row in media["links"] if row["target"]["id"] == a["id"])
    await alice.ok("PATCH", f"/api/media/{media['id']}/links/{link['id']}", {"region": region})
    await alice.ok("POST", f"/api/media/{media['id']}/links", {"person_id": b["id"]})
    portrait = {"media_id": media["id"], "crop": region}
    await alice.ok("PUT", f"/api/people/{a['id']}/portrait", portrait)
    await _merge(alice, a["id"], b["id"])
    kept = await alice.ok("GET", f"/api/people/{b['id']}")
    assert kept["media"][0]["region"] is not None
    assert kept["portrait_url"] and (await download(alice, kept["portrait_url"]))[0] == 200


@pytest.mark.parametrize(
    ("theirs", "ours", "kept", "dropped"),
    [
        ("married", "unknown", "married", None),
        ("married", "partners", "married", "partners"),
        ("partners", "married", "married", "partners"),
        ("unknown", "partners", "partners", None),
    ],
)
async def test_joined_families_are_married_if_either_was_and_keep_both_notes(
    api_database, theirs, ours, kept, dropped
):
    alice = await member(api_database, "alice")
    a, b = await pair(alice, {"sex": "male"}, {"sex": "male"})
    wife = await alice.person(name("Ганна", "Коваленко"), sex="female")
    for who, kind, note in ((a, theirs, "From the parish book"), (b, ours, "From a letter")):
        made = await couple(alice, who, wife, kind)
        await alice.ok("PATCH", f"/api/families/{made['id']}", {"note": note})
    preview = await alice.ok("POST", f"/api/people/{a['id']}/merge-preview", {"into": b["id"]})
    assert preview["dropped"] == (
        [{"field": "family_kind", "kept": kept, "other": dropped, "about": "Ганна Коваленко"}]
        if dropped
        else []
    )
    await _merge(alice, a["id"], b["id"])
    person = await alice.ok("GET", f"/api/people/{b['id']}")
    (family,) = person["relatives"]["families"]
    page = await alice.ok("GET", f"/api/families/{family['family_id']}")
    assert page["kind"] == kept
    assert "From the parish book" in page["note"] and "From a letter" in page["note"]


async def test_the_preview_lists_every_answer_the_survivor_does_not_take(api_database):
    alice = await member(api_database, "alice")
    a, b = await pair(
        alice,
        {"sex": "female", "living_override": True, "biography": "A miller"},
        {"sex": "male", "living_override": False, "biography": "Served in Poltava"},
        source_name=name("Thomas Woodrow", "Wilson", call_name="Woodrow"),
        target_name=name("Thomas Woodrow", "Wilson", call_name="Thomas"),
    )
    preview = await alice.ok("POST", f"/api/people/{a['id']}/merge-preview", {"into": b["id"]})
    assert {(row["field"], row["kept"], row["other"]) for row in preview["dropped"]} == {
        ("sex", "male", "female"),
        ("living", "deceased", "living"),
        ("call_name", "Thomas", "Woodrow"),
    }
    assert preview["moves"]["biography"] == "joined"
    merged = await _merge(alice, a["id"], b["id"])
    assert merged["dropped"] == preview["dropped"]
    kept = merged["person"]
    assert (kept["sex"], kept["living_override"], kept["names"][0]["call_name"]) == (
        "male",
        False,
        "Thomas",
    )
    assert kept["biography"] == "Served in Poltava\n\nA miller"


async def test_nothing_is_listed_where_the_two_agree_or_one_is_silent(api_database):
    alice = await member(api_database, "alice")
    a, b = await pair(alice, {"sex": "male"}, {"sex": "unknown", "biography": "A miller"})
    preview = await alice.ok("POST", f"/api/people/{a['id']}/merge-preview", {"into": b["id"]})
    assert (preview["dropped"], preview["moves"]["biography"]) == ([], "kept")


async def test_an_undone_import_leaves_no_file(owner, api_database, stores):
    ged = lines(
        "0 @I1@ INDI", "1 NAME Olena /Kravets/", "1 OBJE @O1@", "2 _PRIM Y",
        "0 @O1@ OBJE", "1 FILE a.jpg", "2 FORM jpg",
    ).encode()  # fmt: skip
    archive = zipped({"f.ged": ged, "a.jpg": photo()})
    job = await imported(owner, api_database, stores, archive, "f.zip")

    def files() -> list:
        return [path for path in stores[0].root.rglob("*") if path.is_file()]

    assert files()
    await owner.ok("POST", f"/api/imports/{job['id']}/undo")
    await run_worker(api_database, stores[1], stores[0])
    assert files() == []


@pytest.mark.parametrize("version", ["5.5.1", "7.0"])
async def test_child_merge_keeps_each_distinct_famc_extension(owner, api_database, stores, version):
    from tests.gedcom_roundtrip import export

    data = lines(
        "0 @P@ INDI", "1 NAME Parent", "1 FAMS @F@",
        "0 @A@ INDI", "1 NAME Adam", "1 FAMC @F@", "2 _LINKNOTE original", "2 _SAME yes",
        "0 @B@ INDI", "1 NAME Ben", "1 FAMC @F@", "2 _LINKNOTE duplicate", "2 _SAME yes",
        "0 @C@ INDI", "1 NAME Charles", "1 FAMC @F@", "2 _LINKNOTE third",
        "0 @F@ FAM", "1 HUSB @P@", "1 CHIL @A@", "1 CHIL @B@", "1 CHIL @C@",
    )  # fmt: skip
    await imported(owner, api_database, stores, data.encode())
    people = {p["given"]: p["id"] for p in (await owner.ok("GET", "/api/people"))["items"]}
    await _merge(owner, people["Adam"], people["Ben"])
    await _merge(owner, people["Ben"], people["Charles"])
    text = (await export(owner, version)).decode().splitlines()
    assert sorted(row for row in text if row.startswith("2 _LINKNOTE")) == [
        "2 _LINKNOTE duplicate",
        "2 _LINKNOTE original",
        "2 _LINKNOTE third",
    ]
    assert text.count("2 _SAME yes") == 1


async def test_joining_families_resolves_famc_pointers_in_each_original_file(
    owner, api_database, stores
):
    from tests.gedcom_roundtrip import export

    for suffix in ("One", "Two"):
        data = lines(
            "0 @P@ INDI", "1 NAME Father" + suffix, "1 FAMS @F@",
            "0 @M@ INDI", "1 NAME Mother" + suffix, "1 FAMS @F@",
            "0 @A@ INDI", "1 NAME Child" + suffix, "1 FAMC @F@", "2 PEDI adopted",
            "2 _WITNESS @W@", "3 _FROM " + suffix,
            "0 @W@ INDI", "1 NAME Witness" + suffix,
            "0 @F@ FAM", "1 HUSB @P@", "1 WIFE @M@", "1 CHIL @A@",
        )  # fmt: skip
        await imported(owner, api_database, stores, data.encode())
    people = {p["given"]: p["id"] for p in (await owner.ok("GET", "/api/people"))["items"]}
    for who in ("Child", "Father", "Mother"):
        await _merge(owner, people[who + "One"], people[who + "Two"])
    text = (await export(owner, "5.5.1")).decode().splitlines()
    for suffix in ("One", "Two"):
        witness = text[text.index("1 NAME Witness" + suffix) - 1].split()[1]
        assert text[text.index("3 _FROM " + suffix) - 1] == "2 _WITNESS " + witness
