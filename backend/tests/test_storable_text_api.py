"""Free text a database can store, on both legs (audit A-P1-1, A-P2-2, D-P2-1).

A NUL in a name, a place, a title or a note answered 500 on PostgreSQL (and
was stored on SQLite); a line break or a control character in a name or a
title was stored and broke the one-line places it is shown in. The kit's
character policy answers 422 naming the field instead: every text refuses
NUL, single-line texts (names, places, titles, locators, labels) also refuse
Enter, Tab and control characters, and notes, the biography, descriptions,
addresses and citation text keep their line breaks. An upload over its
route's body limit answers the kit's 413, not "missing file".
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app import config
from tests.app_http import app_request_raw
from tests.family_support import member, name
from tests.gedcom_support import imported, lines, photo
from tests.media_support import multipart

pytestmark = pytest.mark.asyncio

NUL = "x\x00y"
ANY_ID = "01900000-0000-7000-8000-000000000000"
# Secrets are hashed and durations parsed: neither is stored as text.
NOT_STORED = {"password", "current_password", "new_password", "currentPassword", "expiresIn"}
_PLAIN = {"uuid", "date", "date-time", "binary"}
# Checked in the kit's route against its username pattern (422
# username_invalid) before any lookup, so the schema publishes no limit.
CHECKED_IN_THE_ROUTE = {("POST", "/api/auth/register", ("username",))}


def _text_fields(schema: dict, components: dict, path: tuple, seen: frozenset) -> list[tuple]:
    """Every free-text string under ``schema``: its path of keys and list items."""

    if "$ref" in schema:
        ref = schema["$ref"].rsplit("/", 1)[-1]
        if ref in seen:
            return []
        return _text_fields(components[ref], components, path, seen | {ref})
    found: list[tuple] = []
    for key in ("anyOf", "oneOf", "allOf"):
        for option in schema.get(key, []):
            found += _text_fields(option, components, path, seen)
    kind = schema.get("type")
    if kind == "string" and "enum" not in schema and schema.get("format") not in _PLAIN:
        found.append(path)
    for key, value in schema.get("properties", {}).items():
        if key not in NOT_STORED:
            found += _text_fields(value, components, (*path, key), seen)
    if kind == "array":
        found += _text_fields(schema.get("items", {}), components, (*path, 0), seen)
    return found


def _json_text_fields() -> list[tuple[str, str, tuple]]:
    from app.main import app

    document = app.openapi()
    components = document["components"]["schemas"]
    cases = []
    for path, operations in document["paths"].items():
        for method, operation in operations.items():
            body = operation.get("requestBody", {}).get("content", {}).get("application/json")
            if body is None:
                continue
            for field in sorted(set(_text_fields(body["schema"], components, (), frozenset()))):
                if (method.upper(), path, field) not in CHECKED_IN_THE_ROUTE:
                    cases.append((method.upper(), path.replace("{", "").replace("}", ""), field))
    return cases


def _body(field: tuple, value: str) -> Any:
    """A body holding ``value`` at ``field`` and nothing else."""

    body: Any = value
    for step in reversed(field):
        body = [body] if isinstance(step, int) else {step: body}
    return body


def _names(error: dict, field: tuple) -> bool:
    """The error's ``loc`` walks to ``field`` (a union may add its model's name)."""

    steps = iter(error["loc"][1:])
    return error["loc"][0] == "body" and all(step in steps for step in field)


def _url(path: str) -> str:
    return "/".join(ANY_ID if part.endswith("_id") else part for part in path.split("/"))


TEXT_FIELDS = _json_text_fields()
OPERATIONS = sorted({(method, path) for method, path, _ in TEXT_FIELDS})


@pytest.mark.parametrize(("method", "path"), OPERATIONS, ids=[f"{m} {p}" for m, p in OPERATIONS])
async def test_a_nul_in_any_text_field_is_refused_by_name(api_database, method, path) -> None:
    anna = await member(api_database, "anna")
    fields = [field for m, p, field in TEXT_FIELDS if (m, p) == (method, path)]
    stored = []
    for field in fields:
        status, body, _ = await anna.call(method, _url(path), _body(field, NUL))
        named = status == 422 and any(_names(error, field) for error in body["detail"])
        if not named:
            stored.append((field, status, str(body)[:160]))
    assert stored == [], stored


SINGLE_LINE = [
    ("POST", "/api/people", {"names": [name("Іван\nПетро", "Коваль")]}, ("names", 0, "given")),
    ("POST", "/api/people", {"names": [name("Іван", "Ко\tваль")]}, ("names", 0, "surname")),
    (
        "POST",
        "/api/people",
        {"names": [name("Іван", patronymic="Пет\rрович")]},
        ("names", 0, "patronymic"),
    ),
    (
        "POST",
        "/api/people",
        {"names": [name("Іван", nickname="Ва\x07ня")]},
        ("names", 0, "nickname"),
    ),
    (
        "POST",
        "/api/people",
        {
            "names": [name("Ганна", "Бойко", type="married")],
            "birth": {"place_text": "Полтава\nУкраїна"},
        },
        ("birth", "place_text"),
    ),
    ("POST", "/api/places", {"names": [{"name": "Полтава\nМісто"}]}, ("names", 0, "name")),
    ("POST", "/api/sources", {"title": "Метрична книга"}, ("title",)),
    ("POST", "/api/sources", {"title": "Книга", "author": "Кон\x7fсисторія"}, ("author",)),
    ("POST", "/api/repositories", {"name": "ДАПО\nархів"}, ("name",)),
    (
        "POST",
        "/api/events",
        {"type": "custom", "custom_type": "Служ\nба", "participants": []},
        ("custom_type",),
    ),
]


@pytest.mark.parametrize(("method", "path", "body", "field"), SINGLE_LINE)
async def test_single_line_texts_refuse_line_breaks_and_controls(
    api_database, method, path, body, field
) -> None:
    anna = await member(api_database, "anna")
    status, answer, _ = await anna.call(method, path, body)
    assert status == 422, answer
    assert [error["type"] for error in answer["detail"] if _names(error, field)] == [
        "text_not_single_line"
    ], answer


async def test_notes_biography_descriptions_and_addresses_keep_their_lines(api_database) -> None:
    anna = await member(api_database, "anna")
    lines_ = "Перший рядок\n\tдругий\r\nтретій"
    person = await anna.person(name("Ганна", "Бойко", note=lines_), biography=lines_)
    page = await anna.ok("GET", f"/api/people/{person['id']}")
    assert page["biography"] == lines_
    assert page["names"][0]["note"] == lines_
    event = await anna.ok(
        "POST",
        "/api/events",
        {
            "type": "occupation",
            "participants": [{"person_id": person["id"]}],
            "description": "Вчителька,\nсільська школа",
            "note": lines_,
        },
    )
    assert (event["description"], event["note"]) == ("Вчителька,\nсільська школа", lines_)
    repository = await anna.ok(
        "POST", "/api/repositories", {"name": "ДАПО", "address": "вул. Соборності, 1\nПолтава"}
    )
    assert repository["address"] == "вул. Соборності, 1\nПолтава"
    source = await anna.ok("POST", "/api/sources", {"title": "Метрична книга", "note": lines_})
    assert source["note"] == lines_
    citation = await anna.ok(
        "POST",
        "/api/citations",
        {"source_id": source["id"], "person_id": person["id"], "excerpt": lines_},
    )
    assert citation["excerpt"] == lines_


async def test_a_photo_title_with_a_nul_is_refused_by_name(api_database, stores) -> None:
    anna = await member(api_database, "anna")
    body, content_type = multipart([(photo(64, 64), "a.jpg")], {"title": "Фото\u0000"})
    status, _headers, raw = await app_request_raw(
        "POST",
        "/api/media",
        body=body,
        content_type=content_type,
        headers={"authorization": f"Bearer {anna.token}"},
        client_host=anna.host,
    )
    assert status == 422, raw
    assert [error["loc"] for error in json.loads(raw)["detail"]] == [["body", "title"]]


@pytest.mark.parametrize(
    ("path", "body_limit"),
    [
        ("/api/media", config.FAMILY_FILE_MAX_BYTES + 1024 * 1024),
        ("/api/missing-media/files", config.FAMILY_FILE_MAX_BYTES + 1024 * 1024),
    ],
)
async def test_an_upload_over_the_route_limit_answers_413(
    api_database, stores, path, body_limit
) -> None:
    anna = await member(api_database, "anna")
    oversized = photo(64, 64) + b"\0" * (config.FAMILY_FILE_MAX_BYTES + 2 * 1024 * 1024)
    body, content_type = multipart([(oversized, "big.jpg")])
    status, _headers, raw = await app_request_raw(
        "POST",
        path,
        body=body,
        content_type=content_type,
        headers={"authorization": f"Bearer {anna.token}"},
        client_host=anna.host,
    )
    assert status == 413, raw[:200]
    detail = json.loads(raw)["detail"]
    assert detail["code"] == "request_body_too_large"
    assert detail["params"]["max_bytes"] >= body_limit - 1024 * 1024


async def test_import_makes_names_titles_and_places_one_line_and_counts_them(
    owner, api_database, stores
) -> None:
    data = lines(
        "0 @I1@ INDI",
        "1 NAME Іван",
        "2 CONT Петро /Коваль/",
        "2 NICK Ваня",
        "3 CONT Ванько",
        "1 BIRT",
        "2 DATE 1901",
        "2 PLAC Полтава,",
        "3 CONT Полтавська губернія",
        "1 EVEN",
        "2 TYPE Служба",
        "3 CONT у війську",
        "1 NOTE Перший рядок",
        "2 CONT другий рядок",
        "1 SOUR @S1@",
        "2 PAGE арк. 12",
        "3 CONT зв.",
        "1 OBJE @M1@",
        "0 @S1@ SOUR",
        "1 TITL Метрична книга",
        "2 CONT Покровської церкви",
        "1 AUTH Полтавська",
        "2 CONT духовна консисторія",
        "1 WWW https://archive.example/book",
        "2 CONT 12",
        "1 REPO @R1@",
        "2 CALN ф. 1,",
        "3 CONT оп. 2",
        "0 @S2@ SOUR",
        "1 ABBR Сповідні",
        "2 CONT відомості",
        "0 @R1@ REPO",
        "1 NAME Державний архів",
        "2 CONT Полтавської області",
        "1 _ABBR ДА",
        "2 CONT ПО",
        "1 _URL https://archive.example/",
        "2 CONT dapo",
        "0 @M1@ OBJE",
        "1 FILE photos/ivan.jpg",
        "2 FORM jpg",
        "2 TITL Іван",
        "3 CONT у Полтаві",
    ).encode()
    done = await imported(owner, api_database, stores, data)
    people = (await owner.ok("GET", "/api/people"))["items"]
    (ivan,) = people
    assert (ivan["given"], ivan["surname"]) == ("Іван Петро", "Коваль")
    page = await owner.ok("GET", f"/api/people/{ivan['id']}")
    assert page["names"][0]["nickname"] == "Ваня Ванько"
    assert page["biography"] == "Перший рядок\nдругий рядок"
    birth = next(event for event in page["events"] if event["type"] == "birth")
    assert birth["place_text"] == "Полтава, Полтавська губернія"
    custom = next(event for event in page["events"] if event["type"] == "custom")
    assert custom["custom_type"] == "Служба у війську"
    sources = (await owner.ok("GET", "/api/sources"))["items"]
    assert sorted(source["title"] for source in sources) == [
        "Метрична книга Покровської церкви",
        "Сповідні відомості",
    ]
    book = next(source for source in sources if source["title"].startswith("Метрична"))
    book = await owner.ok("GET", f"/api/sources/{book['id']}")
    assert (book["author"], book["url"], book["call_number"]) == (
        "Полтавська духовна консисторія",
        "https://archive.example/book 12",
        "ф. 1, оп. 2",
    )
    (archive,) = (await owner.ok("GET", "/api/repositories"))["items"]
    assert (archive["name"], archive["short_name"], archive["url"]) == (
        "Державний архів Полтавської області",
        "ДА ПО",
        "https://archive.example/ dapo",
    )
    (missing,) = (await owner.ok("GET", "/api/missing-media"))["items"]
    assert missing["title"] == "Іван у Полтаві"
    warnings = {item["code"]: item["count"] for item in done["preview"]["warnings"]}
    # The NAME line itself was always read as one line; its parts are counted:
    # NICK, PLAC, TYPE, PAGE, TITL, AUTH, WWW, CALN, ABBR, NAME, _ABBR, _URL, TITL.
    assert warnings.get("line_joined") == 13, done["preview"]["warnings"]
