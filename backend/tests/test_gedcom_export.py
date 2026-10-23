"""GEDCOM export as a client gets it, and round trips through it: import a
file, export it, import the export into an empty archive, and the two
archives are the same (``tests.gedcom_roundtrip.canonical``), the second
export is the first byte for byte (apart from the moment it was written),
and every 7.0 file keeps the 7.0 structure rules. SQLite (FK on) and
PostgreSQL alike.
"""

from __future__ import annotations

import pytest

from app.domain.gedcom import check
from tests.family_support import member
from tests.gedcom_roundtrip import (
    describe,
    differences,
    export,
    kovalenko_archive,
    workspace_of,
)
from tests.gedcom_support import ansel_bytes, fixture, ftb_bytes, imported, photo, zipped


async def round_trip(
    owner, api_database, stores, data: bytes | None, version: str, name="family.ged", media=False
):
    """Import ``data`` (or use what ``owner`` has), export, import the export
    into an empty archive: both archives' descriptions and export texts."""

    if data is not None:
        done = await imported(owner, api_database, stores, data, name)
        assert done["status"] == "done", done
    first, first_text = await describe(api_database, await workspace_of(owner), version, media)
    exported = await export(owner, version, with_media=media)
    if media:
        import io
        import zipfile

        with zipfile.ZipFile(io.BytesIO(exported)) as archive:
            gedcom = archive.read("gedcom.ged")
        if version == "7.0":
            problems = check.check(gedcom.decode("utf-8"))
            assert problems == [], [str(problem) for problem in problems[:10]]
        other = await member(api_database, f"again-{version}".replace(".", ""))
        done = await imported(other, api_database, stores, exported, "export.gdz")
        assert done["status"] == "done", done
        second, second_text = await describe(
            api_database, await workspace_of(other), version, media
        )
        return first, _own_submitter_out(first, second), first_text, second_text
    if version == "7.0":
        problems = check.check(exported.decode("utf-8"))
        assert problems == [], [str(problem) for problem in problems[:10]]
    other = await member(api_database, f"again-{version}".replace(".", ""))
    done = await imported(other, api_database, stores, exported, "export.ged")
    assert done["status"] == "done", done
    second, second_text = await describe(api_database, await workspace_of(other), version)
    return first, _own_submitter_out(first, second), first_text, second_text


def _own_submitter_out(first: dict, second: dict) -> dict:
    """5.5.1 needs a SUBM: an export of an archive without one writes its
    own, which the second archive then keeps as a record of the file."""

    own = ("SUBM", None, (("NAME", "Familyinator3000", ()),))
    if own in second["records"] and own not in first["records"]:
        second = {**second, "records": [r for r in second["records"] if r != own]}
    return second


@pytest.mark.parametrize("version", ["7.0", "5.5.1"])
@pytest.mark.asyncio
async def test_a_family_tree_builder_file_round_trips(owner, api_database, stores, version):
    first, second, first_text, second_text = await round_trip(
        owner, api_database, stores, ftb_bytes(), version
    )
    assert differences(first, second) == []
    assert second_text == first_text


@pytest.mark.parametrize("version", ["7.0", "5.5.1"])
@pytest.mark.asyncio
async def test_a_windows_1251_family_tree_builder_file_round_trips(
    owner, api_database, stores, version
):
    data = ftb_bytes(char="ANSI", encoding="cp1251")
    first, second, first_text, second_text = await round_trip(
        owner, api_database, stores, data, version
    )
    assert first["people"]["@I1@"]["names"][0][1:4] == ("Микола", "Петрович", "Коваленко")
    assert differences(first, second) == []
    assert second_text == first_text


@pytest.mark.parametrize("version", ["7.0", "5.5.1"])
@pytest.mark.asyncio
async def test_a_gramps_ansel_file_round_trips(owner, api_database, stores, version):
    data = ansel_bytes(fixture("gramps-ansel.ged.txt"))
    first, second, first_text, second_text = await round_trip(
        owner, api_database, stores, data, version
    )
    assert first["people"]["@I0000@"]["names"][0][1:4] == ("José", None, "Müller")
    assert first["people"]["@I0002@"]["names"][0][3] == "Straße"
    assert differences(first, second) == []
    assert second_text == first_text


@pytest.mark.parametrize("version", ["7.0", "5.5.1"])
@pytest.mark.asyncio
async def test_a_gedcom_7_file_round_trips(owner, api_database, stores, version):
    data = fixture("seven.ged").encode("utf-8")
    first, second, first_text, second_text = await round_trip(
        owner, api_database, stores, data, version
    )
    assert differences(first, second) == []
    assert second_text == first_text


@pytest.mark.parametrize("version", ["7.0", "5.5.1"])
@pytest.mark.asyncio
async def test_the_kovalenko_archive_round_trips(owner, api_database, stores, version):
    await kovalenko_archive(owner)
    first, second, first_text, second_text = await round_trip(
        owner, api_database, stores, None, version
    )
    # Without the files, the photo comes back as a missing file shown in the
    # same places (and the links say so); everything else is the same.
    assert set(first["media"]) == set(second["missing"]) == {"@O1@"}
    assert second["missing"]["@O1@"][0] == "wedding_1947.jpg"
    rest = ("media", "missing")
    assert (
        differences(
            {k: v for k, v in first.items() if k not in rest},
            {k: v for k, v in second.items() if k not in rest},
        )
        == []
    )
    assert second_text == first_text


@pytest.mark.parametrize("version", ["7.0", "5.5.1"])
@pytest.mark.asyncio
async def test_photos_round_trip_in_a_gedzip(owner, api_database, stores, version):
    await kovalenko_archive(owner)
    data = zipped({"family.ged": ftb_bytes(), "media/mykola.jpg": photo(400, 300)})
    done = await imported(owner, api_database, stores, data, "family.zip")
    assert done["status"] == "done", done
    first, second, first_text, second_text = await round_trip(
        owner, api_database, stores, None, version, media=True
    )
    assert len(first["media"]) == 2
    assert differences(first, second) == []
    assert second_text == first_text


def _official_files() -> list:
    import os
    from pathlib import Path

    folder = os.environ.get("GEDCOM_TESTFILES_DIR")
    if not folder:
        return []
    return sorted(Path(folder).glob("*.ged"))


@pytest.mark.skipif(not _official_files(), reason="GEDCOM_TESTFILES_DIR is not set")
@pytest.mark.parametrize("path", _official_files(), ids=lambda path: path.name)
@pytest.mark.asyncio
async def test_the_official_gedcom_7_test_files_round_trip(owner, api_database, stores, path):
    """FamilySearch's test files (gedcom.io/testfiles/gedcom70), when a copy
    is at hand: their repository has no licence, so none is committed."""

    first, second, first_text, second_text = await round_trip(
        owner, api_database, stores, path.read_bytes(), "7.0"
    )
    assert differences(first, second) == []
    assert second_text == first_text


def _problems(*rows: str) -> list[str]:
    text = "0 HEAD\n1 GEDC\n2 VERS 7.0\n" + "\n".join(rows) + "\n0 TRLR\n"
    return [problem.message for problem in check.check(text)]


def test_the_7_0_checker_knows_a_valid_file():
    assert _problems(
        "0 @I1@ INDI", "1 NAME A /B/", "1 SEX F", "1 FAMS @F1@", "1 _ANY thing", "2 GIVN x",
        "0 @F1@ FAM", "1 WIFE @I1@", "1 MARR", "2 DATE BET 1900 AND 1901", "2 WIFE", "3 AGE 20y",
    ) == []  # fmt: skip


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        (("0 @I1@ INDI", "1 RIN 12"), "RIN is not allowed under INDI"),
        (("0 @I1@ INDI", "1 SEX male"), "'male' is not one of"),
        (("0 @I1@ INDI", "1 SEX M", "1 SEX F"), "SEX at most 1× under INDI"),
        (("0 @I1@ INDI", "1 FAMC @I1@"), "must point to a FAM record"),
        (("0 @I1@ INDI", "1 BIRT", "2 DATE 31 FOO 1900"), "does not parse"),
        (("0 @I1@ INDI", "1 BIRT yes"), "an event's value is Y or nothing"),
        (("0 @I1@ INDI", "1 EVEN"), "TYPE is required under INDI_TYPED"),
        (("0 @I1@ INDI", "1 NOTE a", "2 CONC b"), "CONC is not a structure in 7.0"),
        (("0 @O1@ OBJE", "1 FILE a.jpg", "2 FORM jpg"), "media type 'jpg'"),
        (
            (
                "0 @I1@ INDI",
                "1 OBJE @O1@",
                "0 @O1@ OBJE",
                "1 FILE a.jpg",
                "2 FORM image/jpeg",
                "0 @I2@ INDI",
                "1 OBJE @O1@",
                "2 CROP",
                "3 TOP 1.5",
            ),
            "crop '1.5' must be a whole number",
        ),
        (("0 @I1@ INDI", "1 BIRT", "2 PLAC X", "3 MAP", "4 LATI 50.1", "4 LONG E1"), "latitude"),
        (("1 SCHMA", "2 TAG _STAT"), "not an extension tag and its URI"),
        (("1 SCHMA", "2 TAG STAT https://example.com/stat"), "not an extension tag and its URI"),
        (
            ("1 SCHMA", "2 TAG _STAT https://example.com/a", "2 TAG _STAT https://example.com/b"),
            "_STAT is documented twice",
        ),
    ],
)
def test_the_7_0_checker_finds_what_breaks_the_rules(rows, message):
    assert any(message in found for found in _problems(*rows)), _problems(*rows)


@pytest.mark.asyncio
async def test_the_7_0_file_documents_every_extension_tag_it_writes(owner):
    """B-P3-1: a 7.0 reader learns what ``_STAT`` and the other own tags mean
    from ``HEAD.SCHMA``; the file still keeps the 7.0 rules."""

    from app.domain.gedcom.lines import parse

    await kovalenko_archive(owner)
    one = await owner.person({"type": "birth", "given": "Ганна", "surname": "Ткач"}, sex="female")
    two = await owner.person({"type": "birth", "given": "Іван", "surname": "Мельник"}, sex="male")
    await owner.ok(
        "POST",
        "/api/families",
        {"partner1_id": one["id"], "partner2_id": two["id"], "kind": "partners"},
    )
    text = (await export(owner, "7.0")).decode("utf-8")
    assert check.check(text) == []
    records = parse(text).records
    schema = records[0].first("SCHMA")
    assert schema is not None
    documented = {row.value.split(" ")[0] for row in schema.children if row.tag == "TAG"}

    used: set[str] = set()
    stack = list(records)
    while stack:
        node = stack.pop()
        if node.tag.startswith("_"):
            used.add(node.tag)
        stack.extend(node.children)
    assert "_STAT" in used
    assert used - documented == set()

    five = (await export(owner, "5.5.1")).decode("utf-8")
    assert "SCHMA" not in five


@pytest.mark.asyncio
async def test_one_export_is_built_at_a_time_and_a_client_that_leaves_holds_nothing(
    owner, api_database, stores
):
    import anyio

    from app.application.exports import files
    from app.main import app
    from tests.app_http import app_request_raw

    await imported(owner, api_database, stores, ftb_bytes())
    # An export being built: another is refused.
    assert files._SLOTS.acquire(blocking=False)
    try:
        status, _headers, body = await app_request_raw(
            "GET",
            "/api/export/gedcom",
            headers={"authorization": f"Bearer {owner.token}"},
            client_host=owner.host,
        )
        assert status == 409, body[:200]
        assert b"export.busy" in body
    finally:
        files._SLOTS.release()

    # A client gone before the first byte (the disconnect is already waiting).
    messages: list[dict] = []
    asked = False

    async def receive() -> dict:
        nonlocal asked
        if asked:
            return {"type": "http.disconnect"}
        asked = True
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict) -> None:
        messages.append(message)

    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1",
        "method": "GET", "scheme": "https", "path": "/api/export/gedcom",
        "raw_path": b"/api/export/gedcom", "query_string": b"version=5.5.1", "root_path": "",
        "headers": [(b"authorization", f"Bearer {owner.token}".encode()),
                    (b"host", b"app.example.test")],
        "client": (owner.host, 1234), "server": ("app.example.test", 443),
    }  # fmt: skip
    with anyio.fail_after(10):
        await app(scope, receive, send)
    assert messages[0]["status"] == 200
    # Nothing it held stays held: the next export is written.
    assert (await export(owner)).startswith(b"0 HEAD")


@pytest.mark.asyncio
async def test_a_date_phrase_never_breaks_the_5_5_1_file(owner, api_database, stores):
    import re

    await imported(owner, api_database, stores, ftb_bytes())
    people = (await owner.ok("GET", "/api/people"))["items"]
    phrases = [
        "spring\n0 @I999@ INDI\n1 NAME Injected /Person/",
        "esc\x1bhere\x01",
        "a long phrase " * 35,
    ]
    for phrase in phrases:
        await owner.ok(
            "POST",
            "/api/events",
            {
                "type": "residence",
                "date": {"phrase": phrase[:500]},
                "participants": [{"person_id": people[0]["id"]}],
            },
        )
    # A qualified date with words: 5.5.1 can only carry the words beside it.
    await owner.ok(
        "POST",
        "/api/events",
        {
            "type": "census",
            "date": {"text": "ABT 1921", "phrase": "the famine year"},
            "participants": [{"person_id": people[0]["id"]}],
        },
    )

    def census(described: dict) -> list:
        return sorted(
            event[0]
            for person in described["people"].values()
            for event in person["events"]
            if event[0][0] == "census"
        )

    def written(phrase: str, version: str) -> str:
        phrase = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", phrase[:500])
        return f"({' '.join(phrase.split()) if version == '5.5.1' else phrase.strip()})"

    for version in ("5.5.1", "7.0"):
        data = await export(owner, version)
        text = data.decode("utf-8")
        assert "\n0 @I999@" not in text
        assert not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", text)
        if version == "5.5.1":
            assert "(spring 0 @@I999@@ INDI" in text
            assert max(len(row) for row in text.splitlines()) <= 255
            # 5.5.1 has no PHRASE under DATE; the whole long phrase is a user tag.
            assert not re.search(r"\n\d+ PHRASE ", text)
            assert "\n3 _PHRASE a long phrase" in text
            assert "\n2 DATE ABT 1921\n3 _PHRASE the famine year\n" in text
        other = await member(api_database, f"phrase-{version}".replace(".", ""))
        done = await imported(other, api_database, stores, data, "export.ged")
        assert done["result"]["people"] == len(people), done["result"]
        found, _text = await describe(api_database, await workspace_of(other), version)
        back = sorted(
            event[0][2]
            for person in found["people"].values()
            for event in person["events"]
            if event[0][0] == "residence"
        )
        assert back == sorted(written(phrase, version) for phrase in phrases)
        mine, _text = await describe(api_database, await workspace_of(owner), version)
        assert census(found) == census(mine) != []


@pytest.mark.asyncio
async def test_an_attached_missing_file_keeps_what_its_record_said(owner, api_database, stores):
    from tests.app_http import app_request_raw

    rows = (
        "0 HEAD", "1 GEDC", "2 VERS 7.0",
        "0 @I1@ INDI", "1 NAME Scanned /Once/", "1 OBJE @O1@",
        "0 @O1@ OBJE", "1 FILE scans/page.jpg", "2 FORM image/jpeg", "2 TITL Page 7",
        "1 _KIND scan", "1 _DATE 1921", "1 _PLAC Poltava, Ukraine",
        "0 TRLR",
    )  # fmt: skip
    text = "".join(f"{row}\n" for row in rows)
    await imported(owner, api_database, stores, text.encode())
    boundary = "xBOUNDARYx"
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="page.jpg"\r\n'
            "Content-Type: image/jpeg\r\n\r\n"
        ).encode()
        + photo(300, 400)
        + f"\r\n--{boundary}--\r\n".encode()
    )
    status, _headers, raw = await app_request_raw(
        "POST",
        "/api/missing-media/files",
        body=body,
        content_type=f"multipart/form-data; boundary={boundary}",
        headers={"authorization": f"Bearer {owner.token}"},
        client_host=owner.host,
    )
    assert status == 200 and b'"attached":1' in raw, raw
    exported = (await export(owner)).decode("utf-8")
    record = exported.split("0 @O1@ OBJE\n", 1)[1].split("\n0 ", 1)[0]
    assert "1 _KIND scan" in record
    assert "1 _DATE 1921" in record
    assert "1 _PLAC Poltava, Ukraine" in record
