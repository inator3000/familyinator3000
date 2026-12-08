"""Where a GEDCOM 7.0 export says its own extension tags are described.

``HEAD.SCHMA`` gives each tag the export writes itself a URI: the public reference page,
one section per tag (``docs/reference/gedcom-extensions.md``). Files exported before it was
public named the same sections on the project's Gitea; they must keep importing as before.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.domain.gedcom.lines import parse
from tests.family_support import member
from tests.gedcom_roundtrip import export
from tests.gedcom_support import imported, lines

pytestmark = pytest.mark.asyncio

PUBLIC_PAGE = "https://family.inator3000.app/reference/gedcom-extensions"
OLD_PAGE = (
    "https://gitea.misaka.ai/inator3000/familyinator3000/src/branch/main/docs/gedcom-extensions.md"
)
REFERENCE = Path(__file__).resolve().parents[2] / "docs/reference/gedcom-extensions.md"


def documented(text: str) -> dict[str, str]:
    """``HEAD.SCHMA``'s tags and their URIs."""

    head = parse(text).records[0]
    schema = head.first("SCHMA")
    assert schema is not None
    return dict(row.value.split(" ", 1) for row in schema.children if row.tag == "TAG")


def file_with_schema(page: str) -> bytes:
    return lines(
        "1 SCHMA",
        f"2 TAG _PATR {page}#_patr",
        f"2 TAG _RUFNAME {page}#_rufname",
        "0 @I1@ INDI",
        "1 NAME Anna Eleanor Петрівна /Roosevelt/",
        "2 GIVN Anna Eleanor",
        "2 _PATR Петрівна",
        "2 SURN Roosevelt",
        "2 _RUFNAME Eleanor",
        "1 SEX F",
        version="7.0",
    ).encode()


async def test_every_tag_a_7_0_export_documents_points_at_its_section_of_the_public_page(
    api_database, stores
):
    owner = await member(api_database, "exporter")
    await imported(owner, api_database, stores, file_with_schema(PUBLIC_PAGE))
    text = (await export(owner, "7.0")).decode("utf-8-sig")

    uris = documented(text)
    assert {"_PATR", "_RUFNAME"} <= set(uris)
    anchors = set(re.findall(r"^## (_[A-Z]+) \{#(_[a-z]+)\}$", REFERENCE.read_text(), re.MULTILINE))
    for tag, uri in uris.items():
        page, _, fragment = uri.partition("#")
        assert page == PUBLIC_PAGE, uri
        # The page has a section with exactly that anchor, so the link opens it.
        assert (tag, fragment) in anchors, uri
    assert "gitea" not in text


@pytest.mark.parametrize("page", [PUBLIC_PAGE, OLD_PAGE], ids=["public", "old-gitea"])
async def test_a_file_whose_schema_names_the_old_or_the_public_page_imports_the_same(
    api_database, stores, page
):
    owner = await member(api_database, "importer")
    job = await imported(owner, api_database, stores, file_with_schema(page))
    assert job["status"] == "done", job

    listed = await owner.ok("GET", "/api/people")
    [person] = listed["items"]
    full = await owner.ok("GET", f"/api/people/{person['id']}")
    name = full["names"][0]
    assert (name["given"], name["patronymic"], name["surname"], name["call_name"]) == (
        "Anna Eleanor",
        "Петрівна",
        "Roosevelt",
        "Eleanor",
    )
    # Exported again, the file points at the public page whatever it came with.
    again = documented((await export(owner, "7.0")).decode("utf-8-sig"))
    assert again["_PATR"] == f"{PUBLIC_PAGE}#_patr"
