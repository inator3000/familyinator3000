"""Import follow-ups (Misaka 19210): the preview's «already in the archive» and «twice in
the file» use Research's «Possible duplicates» rule (a name the same in any script and a
birth within two years, or the same parents), a merge carries the merged person's kept
GEDCOM lines to the survivor so the export still writes them, and two families of one
couple in a file import as one (audit B-P2-2)."""

from __future__ import annotations

import pytest

from app.application.imports.writer import Writer
from tests.family_support import name, vital
from tests.gedcom_roundtrip import export
from tests.gedcom_support import imported, lines, run_worker, upload

pytestmark = pytest.mark.asyncio


async def _preview(owner, *rows: str) -> dict:
    status, job = await upload(owner, lines(*rows).encode())
    assert status == 201, job
    return job["preview"]["duplicates"]


async def test_the_preview_finds_a_namesake_of_the_archive_in_another_script(owner) -> None:
    await owner.person(name("Іван", "Коваленко"), sex="male", birth=vital("1890"))
    found = await _preview(
        owner,
        "0 @I1@ INDI",
        "1 NAME Ivan /Kovalenko/",
        "1 BIRT",
        "2 DATE 1891",
        "0 @I2@ INDI",
        "1 NAME Ivan /Kovalenko/",
        "1 BIRT",
        "2 DATE 1895",
    )
    assert found == {"count": 1, "examples": ["Ivan Kovalenko (b. 1891) — already in the archive"]}


async def test_the_preview_finds_children_of_one_couple_named_alike(owner) -> None:
    found = await _preview(
        owner,
        "0 @I1@ INDI",
        "1 NAME Петро /Бондар/",
        "0 @I2@ INDI",
        "1 NAME Petro /Bondar/",
        "0 @I3@ INDI",
        "1 NAME Остап /Бондар/",
        "0 @I4@ INDI",
        "1 NAME Оксана /Бондар/",
        "0 @I5@ INDI",
        "1 NAME Остап /Бондар/",
        "1 BIRT",
        "2 DATE 1930",
        "0 @F1@ FAM",
        "1 HUSB @I3@",
        "1 WIFE @I4@",
        "1 CHIL @I1@",
        "1 CHIL @I2@",
    )
    # Petro twice (the same parents, no births); the two Ostaps have no shared parents
    # and only one birth: not suggested.
    assert found == {"count": 1, "examples": ["Petro Bondar — twice in the file"]}


async def test_the_preview_leaves_births_three_years_apart(owner) -> None:
    await owner.person(name("Марія", "Ткач"), sex="female", birth=vital("1900"))
    found = await _preview(owner, "0 @I1@ INDI", "1 NAME Mariia /Tkach/", "1 BIRT", "2 DATE 1903")
    assert found == {"count": 0, "examples": []}


async def _people(owner) -> dict[str, dict]:
    found = {}
    for item in (await owner.ok("GET", "/api/people"))["items"]:
        found.setdefault(item["given"], []).append(
            await owner.ok("GET", f"/api/people/{item['id']}")
        )
    return found


async def test_two_families_of_one_couple_import_as_one(owner, api_database, stores) -> None:
    job = await imported(
        owner,
        api_database,
        stores,
        lines(
            "0 @I1@ INDI",
            "1 NAME Василь /Гуменюк/",
            "1 SEX M",
            "0 @I2@ INDI",
            "1 NAME Ольга /Гуменюк/",
            "1 SEX F",
            "0 @I3@ INDI",
            "1 NAME Іван /Гуменюк/",
            "0 @I4@ INDI",
            "1 NAME Марта /Гуменюк/",
            "0 @F1@ FAM",
            "1 HUSB @I1@",
            "1 WIFE @I2@",
            "1 CHIL @I3@",
            "0 @F2@ FAM",
            "1 HUSB @I1@",
            "1 WIFE @I2@",
            "1 CHIL @I4@",
            "1 MARR",
            "2 DATE 1920",
        ).encode(),
    )
    warnings = {item["code"]: item for item in job["preview"]["warnings"]}
    assert warnings["families_merged"]["examples"] == ["@F2@ → @F1@"]
    assert job["result"]["families"] == 1
    (vasyl,) = (await _people(owner))["Василь"]
    (family,) = vasyl["relatives"]["families"]
    assert family["kind"] == "married"
    assert sorted(child["person"]["given"] for child in family["children"]) == ["Іван", "Марта"]
    events = await owner.ok("GET", f"/api/families/{family['family_id']}")
    assert [event["type"] for event in events["events"]] == ["marriage"]


def _couple(uid: str, tag: str) -> bytes:
    return lines(
        "0 @I1@ INDI",
        "1 NAME Тарас /Дорошенко/",
        "1 SEX M",
        "1 BIRT",
        "2 DATE 1891",
        f"1 _UID {uid}",
        "0 @I2@ INDI",
        "1 NAME Ганна /Лисенко/",
        "1 SEX F",
        "0 @I3@ INDI",
        "1 NAME Остап /Дорошенко/",
        "1 SEX M",
        "1 FAMC @F1@",
        f"2 _FAMCTAG {tag}",
        "0 @F1@ FAM",
        "1 HUSB @I1@",
        "1 WIFE @I2@",
        "1 CHIL @I3@",
        f"1 _MSTAT {tag}",
    ).encode()


def _records(text: str, tag: str) -> list[str]:
    """The level-0 records of the export of one kind, each as its text."""

    return [
        "0 " + chunk
        for chunk in ("\n" + text).split("\n0 ")[1:]
        if chunk.split("\n")[0].split(" ")[1:2] == [tag]
    ]


async def test_a_merge_keeps_the_merged_peoples_gedcom_lines_in_the_export(
    owner, api_database, stores
) -> None:
    mine = await owner.person(name("Тарас", "Дорошенко"), sex="male", birth=vital("1891"))
    my_ostap = await owner.person(name("Остап", "Дорошенко"), sex="male")
    await imported(owner, api_database, stores, _couple("AAA111", "one"), name="first.ged")
    await imported(owner, api_database, stores, _couple("BBB222", "two"), name="second.ged")
    people = await _people(owner)

    def theirs(given: str) -> list[dict]:
        found = [p for p in people[given] if p["id"] not in (mine["id"], my_ostap["id"])]
        return sorted(found, key=lambda person: person["id"])

    first, second = theirs("Тарас")
    ostap_one, _ostap_two = theirs("Остап")  # (by id: the first file's first)
    # Into the member's own Taras (no kept lines of its own); the first file's Ostap into
    # the member's own Ostap (his FAMC line follows him); then the second file's Taras and
    # Hanna into the first's: their two families join (the second Ostap's FAMC line
    # follows his link into the joined family).
    await owner.ok("POST", f"/api/people/{first['id']}/merge", {"into": mine["id"]})
    await owner.ok("POST", f"/api/people/{ostap_one['id']}/merge", {"into": my_ostap["id"]})
    await owner.ok("POST", f"/api/people/{second['id']}/merge", {"into": mine["id"]})
    hanna_one, hanna_two = sorted(people["Ганна"], key=lambda person: person["id"])
    await owner.ok("POST", f"/api/people/{hanna_two['id']}/merge", {"into": hanna_one["id"]})

    text = (await export(owner, "5.5.1")).decode("utf-8-sig")
    (taras,) = [record for record in _records(text, "INDI") if "Тарас" in record]
    assert "1 _UID AAA111" in taras and "1 _UID BBB222" in taras
    (family,) = _records(text, "FAM")
    assert "1 _MSTAT one" in family and "1 _MSTAT two" in family
    ostaps = [record for record in _records(text, "INDI") if "Остап" in record]
    tags = sorted(
        record.split("\n2 _FAMCTAG ")[1].split("\n")[0]
        for record in ostaps
        if "\n2 _FAMCTAG " in record
    )
    assert tags == ["one", "two"], ostaps
    assert all("1 FAMC " + family.split(" ")[1] in record for record in ostaps)


@pytest.mark.parametrize("direction", ["theirs into mine", "mine into theirs"])
async def test_a_merge_waits_while_the_import_runs(
    owner, api_database, stores, monkeypatch, direction
) -> None:
    """A running import may still be cancelled, and the cancel removes what it wrote: a
    merge with one of its people then would take the member's person or what was merged
    into it along. So a merge waits, as attaching missing files does (Rei r1, r2 on #93)."""

    mine = await owner.person(name("Тарас", "Дорошенко"), sex="male", birth=vital("1891"))
    status, job = await upload(owner, _couple("AAA111", "one"))
    assert status == 201, job
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    original = Writer.run
    answers = []

    async def run_merge_then_cancel(self, done):
        await original(self, done)
        (theirs,) = [p for p in (await _people(owner))["Тарас"] if p["id"] != mine["id"]]
        source, into = (theirs, mine) if direction == "theirs into mine" else (mine, theirs)
        for path in ("merge-preview", "merge"):
            answers.append(
                await owner.refused(
                    "POST", f"/api/people/{source['id']}/{path}", {"into": into["id"]}
                )
            )
        await owner.ok("POST", f"/api/imports/{job['id']}/cancel")

    monkeypatch.setattr(Writer, "run", run_merge_then_cancel)
    await run_worker(api_database, stores[1], stores[0])
    assert [(status, code) for status, code, _params in answers] == [
        (409, "import.in_progress")
    ] * 2
    assert (await owner.ok("GET", f"/api/imports/{job['id']}"))["status"] == "cancelled"
    assert [p["id"] for p in (await owner.ok("GET", "/api/people"))["items"]] == [mine["id"]]


async def test_a_survivor_is_not_counted_as_the_merged_persons_import(
    owner, api_database, stores
) -> None:
    mine = await owner.person(name("Тарас", "Дорошенко"), sex="male", birth=vital("1891"))
    job = await imported(owner, api_database, stores, _couple("AAA111", "one"))
    (theirs,) = [p for p in (await _people(owner))["Тарас"] if p["id"] != mine["id"]]
    await owner.ok("POST", f"/api/people/{theirs['id']}/merge", {"into": mine["id"]})
    state = await owner.ok("GET", f"/api/imports/{job['id']}/undo")
    # Hanna and Ostap: not the member's Taras the imported one was merged into.
    assert (state["available"], state["person"], state["event"]) == (False, 2, 0)


LOCAL_DATES = {
    "07.07.2012": ("7 Jul 2012", "INT 7 JUL 2012 (07.07.2012)"),
    "07.2012": ("Jul 2012", "INT JUL 2012 (07.2012)"),
    "2012-07-07": ("7 Jul 2012", "INT 7 JUL 2012 (2012-07-07)"),
    "7 липня 2012 р.": ("7 Jul 2012", "INT 7 JUL 2012 (7 липня 2012 р.)"),
    "5 июня 1901 года": ("5 Jun 1901", "INT 5 JUN 1901 (5 июня 1901 года)"),
    "1912 р.": ("1912", "INT 1912 (1912 р.)"),
}


async def test_the_import_reads_local_date_forms_keeping_the_text(
    owner, api_database, stores
) -> None:
    rows = []
    for index, text in enumerate([*LOCAL_DATES, "1799/00", "15 MAY 1921"], start=1):
        rows += [f"0 @I{index}@ INDI", f"1 NAME Особа{index} /Тестова/", "1 RESI", f"2 DATE {text}"]
    job = await imported(owner, api_database, stores, lines(*rows).encode())
    warnings = {item["code"]: item for item in job["preview"]["warnings"]}
    assert warnings["date_local_form"]["count"] == len(LOCAL_DATES)
    assert warnings["date_local_form"]["examples"][0] == "@I1@ RESI: 07.07.2012 → 7 Jul 2012"
    assert warnings["date_as_phrase"]["count"] == 1
    found = {}
    for item in (await owner.ok("GET", "/api/people"))["items"]:
        page = await owner.ok("GET", f"/api/people/{item['id']}")
        (event,) = page["events"]
        found[event["date"]["phrase"] or event["date"]["display"]] = event["date"]
    for text, (display, gedcom) in LOCAL_DATES.items():
        date = found[text]
        assert (date["display"], date["gedcom"]) == (display, gedcom), text
        assert date["earliest"] is not None, text
    # A dual year stays words only; a GEDCOM date reads as before.
    assert found["1799/00"]["start"] is None
    assert (found["15 May 1921"]["phrase"], found["15 May 1921"]["gedcom"]) == (None, "15 MAY 1921")
