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
from app.domain.text import one_line
from tests.app_http import app_request_raw
from tests.family_support import member, name
from tests.gedcom_support import imported, lines, photo, zipped
from tests.media_support import multipart

pytestmark = pytest.mark.asyncio

NUL = "x\x00y"
ANY_ID = "01900000-0000-7000-8000-000000000000"
# Secrets are hashed and durations parsed: neither is stored as text.
NOT_STORED = {"password", "current_password", "new_password", "currentPassword", "expiresIn"}
_PLAIN = {"uuid", "date", "date-time", "binary"}
# Checked in the kit's route against its username pattern (422
# username_invalid) before any lookup, so the schema publishes no limit.
CHECKED_IN_THE_ROUTE = {
    ("POST", "/api/auth/register", ("username",)),
    # An admin's password-reset code: only its SHA-256 is looked up, never
    # stored as text (backend-kit admin).
    ("POST", "/api/auth/password-reset", ("code",)),
    # backend-kit notifications: times and a zone, parsed against the clock and the zone
    # list (400 invalid_quiet_hours); ntfy, which Familyinator does not offer (400
    # invalid_ntfy, nothing stored).
    ("PUT", "/api/notifications/preferences", ("daily", "send_at")),
    ("PUT", "/api/notifications/preferences", ("quiet_hours", "from")),
    ("PUT", "/api/notifications/preferences", ("quiet_hours", "to")),
    ("PUT", "/api/notifications/preferences", ("quiet_hours", "time_zone")),
    ("PUT", "/api/notifications/preferences", ("ntfy", "url")),
    ("PUT", "/api/notifications/preferences", ("ntfy", "token")),
    # backend-kit push: an endpoint is an HTTPS URL at a known push service and the keys
    # base64url P-256 material, checked in the route (422 push_subscription_invalid);
    # unsubscribe and test only look an endpoint up.
    ("POST", "/api/push/subscribe", ("endpoint",)),
    ("POST", "/api/push/subscribe", ("keys", "auth")),
    ("POST", "/api/push/subscribe", ("keys", "p256dh")),
    ("POST", "/api/push/unsubscribe", ("endpoint",)),
    ("POST", "/api/push/test", ("endpoint",)),
}
# A route that needs the rest of its body before a field is read: the field is set in it.
WHOLE_BODY = {
    ("POST", "/api/push/subscribe"): {
        "endpoint": "https://fcm.googleapis.com/fcm/send/storable-text",
        "keys": {"p256dh": "B" * 87, "auth": "A" * 22},
    },
}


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


def _body(field: tuple, value: str, method: str = "", path: str = "") -> Any:
    """A body holding ``value`` at ``field``, and nothing else but what the route needs
    first (``WHOLE_BODY``)."""

    body: Any = value
    for step in reversed(field):
        body = [body] if isinstance(step, int) else {step: body}
    whole = WHOLE_BODY.get((method, path))
    return {**whole, **body} if whole else body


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
        status, body, _ = await anna.call(method, _url(path), _body(field, NUL, method, path))
        named = status == 422 and any(_names(error, field) for error in body["detail"])
        if not named:
            stored.append((field, status, str(body)[:160]))
    assert stored == [], stored


# Kept with their line breaks: notes, the biography, descriptions, an address
# and citation text; and dates, which their own parser reads.
MULTI_LINE = {"note", "biography", "description", "address", "excerpt"}
DATE_PARTS = {"text", "phrase"}
# The kit trims a pasted invite code (and its line break) in the route; only a
# NUL is refused by the schema.
# A workspace's delete confirmation is compared with its name, never stored:
# a line break only fails the comparison (backend-kit 2.16.3).
NUL_ONLY = {
    ("POST", "/api/auth/register", ("invite_code",)),
    ("DELETE", "/api/workspaces/workspace_id", ("confirm_name",)),
}
# Checked against their own stricter rule, which refuses a line break by the
# field's name too: a time zone is an IANA name from the zone list, a locale a
# BCP 47 tag (backend-kit preferences).
OWN_RULE = {
    ("PATCH", "/api/auth/preferences"),
    # A device's name is one line by backend-kit push's own rule (value_error by name).
    ("POST", "/api/push/subscribe"),
    ("PATCH", "/api/push/devices/device_id"),
    # The sign-up's locale is a BCP 47 tag too (backend-kit 2.29).
    ("POST", "/api/auth/register", ("locale",)),
}


def _keeps_lines(path: str, field: tuple) -> bool:
    leaf = field[-1]
    if path in ("/api/invites", "/api/workspaces/workspace_id/invites"):
        return False  # the kit's invite notes (instance and workspace) are one line
    if leaf in MULTI_LINE:
        return True
    # A date, or a place name's or parent link's period of validity.
    in_date = path == "/api/dates/preview" or (len(field) > 1 and field[-2] in ("date", "valid"))
    return leaf in DATE_PARTS and in_date


@pytest.mark.parametrize(("method", "path"), OPERATIONS, ids=[f"{m} {p}" for m, p in OPERATIONS])
async def test_every_text_field_is_one_line_or_named_multi_line(api_database, method, path) -> None:
    """Each text field takes a side: a line break is refused by name, or the
    field is one that keeps line breaks."""

    anna = await member(api_database, "anna")
    fields = [field for m, p, field in TEXT_FIELDS if (m, p) == (method, path)]
    wrong = []
    for field in fields:
        status, body, _ = await anna.call(
            method, _url(path), _body(field, "Іван\nПетро", method, path)
        )
        errors = body["detail"] if status == 422 and isinstance(body["detail"], list) else []
        named = [error["type"] for error in errors if _names(error, field)]
        if _keeps_lines(path, field) or (method, path, field) in NUL_ONLY:
            if named:
                wrong.append((field, "refused", named))
        # Name forms keep their own stricter one-word rule; so do the preferences.
        elif not named or (
            named != ["text_not_single_line"]
            and not path.startswith("/api/name-forms")
            and (method, path) not in OWN_RULE
            and (method, path, field) not in OWN_RULE
        ):
            wrong.append((field, "kept", status, str(body)[:160]))
    assert wrong == [], wrong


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


async def test_a_title_taken_from_the_file_name_is_one_line(api_database, stores) -> None:
    anna = await member(api_database, "anna")
    body, content_type = multipart([(photo(64, 64), "Ганна\u2028Бойко\x85\t1962\u2029рік.jpg")])
    status, _headers, raw = await app_request_raw(
        "POST",
        "/api/media",
        body=body,
        content_type=content_type,
        headers={"authorization": f"Bearer {anna.token}"},
        client_host=anna.host,
    )
    assert status == 201, raw
    (item,) = json.loads(raw)["items"]
    assert item["title"] == "Ганна Бойко 1962 рік"
    # The title can be saved back unchanged.
    status, answer, _ = await anna.call(
        "PATCH", f"/api/media/{item['id']}", {"title": item["title"]}
    )
    assert status == 200, (item["title"], answer)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Ганна\tБойко", "Ганна Бойко"),
        ("Ганна\nБойко", "Ганна Бойко"),
        ("Ганна \r\n Бойко", "Ганна Бойко"),
        ("Ганна\vБойко", "Ганна Бойко"),
        ("Ганна\fБойко", "Ганна Бойко"),
        ("Ганна\x85Бойко", "Ганна Бойко"),
        ("Ганна\u2028Бойко", "Ганна Бойко"),
        ("Ганна\u2029Бойко", "Ганна Бойко"),
        ("Ганна\x00\x01\x1b\x7f\x9fБойко", "ГаннаБойко"),
    ],
    ids=["tab", "lf", "crlf", "vt", "ff", "nel", "ls", "ps", "controls"],
)
async def test_one_line_makes_breaks_a_space_and_drops_other_controls(raw, expected) -> None:
    assert one_line(raw) == expected


async def test_a_gedzip_photo_titled_by_its_file_name_is_one_line(
    owner, api_database, stores
) -> None:
    member_name = "Ганна\tБойко 1962.jpg"
    gedcom = lines(
        "0 @I1@ INDI", "1 NAME Ганна /Бойко/", "1 OBJE @M1@",
        "0 @M1@ OBJE", f"1 FILE media/{member_name}", "2 FORM jpg",
    ).encode()  # fmt: skip
    data = zipped({"family.ged": gedcom, f"media/{member_name}": photo(64, 64)})
    done = await imported(owner, api_database, stores, data, "family.zip")
    assert done["result"]["media"] == 1, done["result"]
    (item,) = (await owner.ok("GET", "/api/media"))["items"]
    assert item["title"] == "Ганна Бойко 1962"
    status, answer, _ = await owner.call(
        "PATCH", f"/api/media/{item['id']}", {"title": item["title"]}
    )
    assert status == 200, (item["title"], answer)


async def test_a_missing_photo_titled_by_its_file_name_is_one_line(
    owner, api_database, stores
) -> None:
    file_name = "Ганна\tБойко 1962.jpg"
    gedcom = lines(
        "0 @I1@ INDI", "1 NAME Ганна /Бойко/", "1 OBJE @M1@",
        "0 @M1@ OBJE", f"1 FILE photos/{file_name}", "2 FORM jpg",
    ).encode()  # fmt: skip
    await imported(owner, api_database, stores, gedcom)
    body, content_type = multipart([(photo(64, 64), file_name)], content_type="image/jpeg")
    status, _headers, raw = await app_request_raw(
        "POST",
        "/api/missing-media/files",
        body=body,
        content_type=content_type,
        headers={"authorization": f"Bearer {owner.token}"},
        client_host=owner.host,
    )
    assert status == 200, raw
    assert json.loads(raw)["attached"] == 1, raw
    (item,) = (await owner.ok("GET", "/api/media"))["items"]
    assert item["title"] == "Ганна Бойко 1962"
    status, answer, _ = await owner.call(
        "PATCH", f"/api/media/{item['id']}", {"title": item["title"]}
    )
    assert status == 200, (item["title"], answer)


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
        "2 SOUR Ревізька казка",
        "3 CONT 1850 року",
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
        "Ревізька казка 1850 року",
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
    # NICK, PLAC, an inline SOUR, TYPE, PAGE, TITL, AUTH, WWW, CALN, ABBR, NAME,
    # _ABBR, _URL, TITL.
    assert warnings.get("line_joined") == 14, done["preview"]["warnings"]
