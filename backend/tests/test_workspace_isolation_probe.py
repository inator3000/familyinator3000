"""Every route against another workspace's ids (audit A-P2-1): backend-kit's
cross-workspace probe calls each id-taking route as workspace A with workspace
B's ids, and must get exactly what an id that never existed gets, with nothing of
B's in any answer and nothing of B's changed; A's own ids must get through.

Both workspaces hold a twin of every kind of row a route can name. A DELETE route
and a route whose control would spoil another's (a merge, a start) get rows of
their own (``route_ids``), since the controls all write to A. SQLite (FK on) and
PostgreSQL alike.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from inator_backend_kit.workspace_testing import (
    BodyVariants,
    ProbeRequest,
    ProbeResponse,
    RouteIds,
    run_cross_workspace_probes,
)

from app.application import clock
from tests.app_http import app_request_raw
from tests.family_support import Member, member, name, vital
from tests.gedcom_support import ftb_bytes, imported
from tests.gedcom_support import upload as upload_gedcom
from tests.invites_support import everyone_creates_invites
from tests.media_support import gps_jpeg, image_bytes, upload

pytestmark = pytest.mark.asyncio


def client(m: Member):
    async def call(request: ProbeRequest) -> ProbeResponse:
        body = json.dumps(request.json_body).encode() if request.json_body is not None else None
        status, _headers, out = await app_request_raw(
            request.method,
            request.url,
            body=body,
            content_type="application/json" if body is not None else None,
            headers={
                "authorization": f"Bearer {m.token}",
                **({"x-workspace-id": m.workspace} if m.workspace is not None else {}),
            },
            client_host=m.host,
        )
        return ProbeResponse(status, out.decode("utf-8", "replace"))

    return call


TOWN = {"Aaa": (47.1234, 29.4321), "Bbb": (48.7654, 31.5678)}
# The moment the seed and the lists read: «Given» is born on this day.
TODAY = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)


@pytest.fixture
def today(monkeypatch) -> None:
    monkeypatch.setattr(clock, "now", lambda: TODAY)


async def seed(m: Member, tag: str, database, stores) -> dict[str, str]:
    """A twin archive; every name and note carries ``tag`` (B's are the markers). The
    GEDCOM import's rows are the same in both: only its file names carry the tag."""

    async def person(given: str, surname: str = f"Surname{tag}", **fields) -> str:
        return (await m.person(name(f"{given}{tag}", surname), **fields))["id"]

    async def family(**fields) -> str:
        return (await m.ok("POST", "/api/families", fields))["id"]

    async def place(text: str, **fields) -> str:
        names = [{"name": f"{text}{tag}"}]
        return (await m.ok("POST", "/api/places", {"names": names, **fields}))["id"]

    async def photo(title: str) -> str:
        status, body = await upload(m, image_bytes(size=(300, 300)), "p.png", title=f"{title}{tag}")
        assert status == 201, body
        return body["id"]

    ids: dict[str, str] = {}
    # Born today: the upcoming list has them (its default range starts today).
    ids["person_id"] = await person("Given", sex="male", birth=vital("15 JUN 1950"))
    ids["partner2_id"] = await person("Wife", sex="female")
    ids["child_id"] = await person("Kid")
    ids["family_id"] = await family(
        partner1_id=ids["person_id"],
        partner2_id=ids["partner2_id"],
        kind="married",
        children=[{"person_id": ids["child_id"]}],
    )
    ids["relative_id"] = await person("Lone")
    ids["other_parent_id"] = await person("Other")
    ids["new_child_id"] = await person("Linked")
    ids["kid2_id"] = await person("Kid2")
    ids["family2_id"] = await family(
        partner1_id=await person("Parent2"), children=[{"person_id": ids["kid2_id"]}]
    )
    ids["merge_from"] = await person("Twin")
    ids["merge_into"] = await person("Twin", f"Other{tag}")
    ids["merged_from"] = await person("Double")
    ids["merged_into"] = await person("Double", f"Other{tag}")
    # Each pair's families of one couple disagree on a child (birth / adopted), so a
    # merge can carry a choice of its own (``relations``).
    for pair in ("merge", "merged"):
        spouse = await person(f"{pair}Spouse")
        ids[f"{pair}_kid"] = kid = await person(f"{pair}Kid")
        ids[f"{pair}_family"] = await family(
            partner1_id=ids[f"{pair}_into"], partner2_id=spouse, children=[{"person_id": kid}]
        )
        await family(
            partner1_id=spouse,
            partner2_id=ids[f"{pair}_from"],
            children=[{"person_id": kid, "relation2": "adopted"}],
        )
    # Names the same entities as other routes do.
    ids["partner1_id"], ids["from"], ids["to"] = (
        ids["person_id"],
        ids["person_id"],
        ids["partner2_id"],
    )
    ids["person_name_id"] = (await m.ok("GET", f"/api/people/{ids['person_id']}"))["names"][0]["id"]
    # With coordinates each archive's own: a pin on the map, the numbers themselves markers.
    latitude, longitude = TOWN[tag]
    ids["place_id"] = await place("Town", latitude=latitude, longitude=longitude)
    ids["into"] = await place("Village")
    ids["place_merged"] = await place("Hamlet")
    ids["parent_id"] = await place("Region")
    ids["event_id"] = (
        await m.ok(
            "POST",
            "/api/events",
            {
                "type": "marriage",
                "participants": [
                    {"family_id": ids["family_id"]},
                    {"person_id": ids["person_id"], "role": "witness"},
                ],
                "place_id": ids["place_id"],
                "note": f"Note{tag}",
            },
        )
    )["id"]
    ids["repository_id"] = (await m.ok("POST", "/api/repositories", {"name": f"Archive{tag}"}))[
        "id"
    ]
    ids["source_id"] = (
        await m.ok(
            "POST", "/api/sources", {"title": f"Book{tag}", "repository_id": ids["repository_id"]}
        )
    )["id"]
    ids["citation_id"] = (
        await m.ok(
            "POST",
            "/api/citations",
            {"source_id": ids["source_id"], "person_id": ids["person_id"], "page": f"Page{tag}"},
        )
    )["id"]
    ids["media_id"] = await photo("Photo")
    linked = await m.ok(
        "POST", f"/api/media/{ids['media_id']}/links", {"person_id": ids["person_id"]}
    )
    ids["link_id"] = linked["links"][0]["id"]
    status, located = await upload(m, gps_jpeg(), "g.jpg", title=f"Gps{tag}")
    assert status == 201, located
    ids["media2_id"] = await photo("Loose")
    ids["media3_id"] = await photo("Unlinked")
    unlinked = await m.ok(
        "POST", f"/api/media/{ids['media3_id']}/links", {"person_id": ids["relative_id"]}
    )
    ids["link3_id"] = unlinked["links"][0]["id"]
    portrait = await m.ok(
        "PUT",
        f"/api/people/{ids['person_id']}/portrait",
        {"media_id": ids["media_id"], "crop": {"x": 0, "y": 0, "w": 0.5, "h": 0.5}},
    )
    ids["portrait_id"] = portrait["portrait_url"].rstrip("/").split("/")[-1].split("?")[0]
    ids["pat_rule"] = (
        await m.ok(
            "POST",
            "/api/name-forms/patronymics",
            {
                "kind": "exact",
                "name": f"Ostap{tag}",
                "son": f"Ostapovych{tag}",
                "daughter": f"Ostapivna{tag}",
            },
        )
    )["id"]
    ids["sur_rule"] = (
        await m.ok(
            "POST",
            "/api/name-forms/surnames",
            {"masculine": f"Kov{tag}skyi", "feminine": f"Kov{tag}ska"},
        )
    )["id"]
    token = await m.ok("POST", "/api/tokens", {"name": f"tok{tag}"})
    ids["token_id"] = token.get("id") or token["token"]["id"]
    ids["code"] = (await m.ok("POST", "/api/invites", {"note": f"inv{tag}"}))["code"]

    # Rows a DELETE control removes, one each, so it spoils no other control.
    doomed_person = await person("Doomed")
    ids["doomed_person"] = doomed_person
    ids["doomed_family"] = await family(partner1_id=await person("Alone"))
    ids["doomed_event"] = (
        await m.ok(
            "POST",
            "/api/events",
            {"type": "residence", "participants": [{"person_id": doomed_person}]},
        )
    )["id"]
    ids["doomed_repository"] = (await m.ok("POST", "/api/repositories", {"name": f"Gone{tag}"}))[
        "id"
    ]
    ids["doomed_source"] = (await m.ok("POST", "/api/sources", {"title": f"Gone{tag}"}))["id"]
    ids["doomed_citation"] = (
        await m.ok(
            "POST", "/api/citations", {"source_id": ids["source_id"], "person_id": doomed_person}
        )
    )["id"]
    ids["doomed_media"] = await photo("Gone")
    ids["doomed_place"] = await place("Ruin")

    # Imports: one finished (its undo and the missing file it left), one previewed
    # for each route that moves an import on.
    gedcom = ftb_bytes(photo_path=f"Missing{tag}.jpg")
    done = await imported(m, database, stores, gedcom, f"Family{tag}.ged")
    assert done["status"] == "done", done
    ids["import_id"] = done["id"]
    # One upload waits for review at a time.
    status, job = await upload_gedcom(m, ftb_bytes(), "review.ged")
    assert status == 201, job
    ids["import_review"] = job["id"]
    entries = (await m.ok("GET", "/api/missing-media"))["items"]
    ids["entry_id"] = entries[0]["id"]
    # Workspace management: a shared archive of m's with a pending invite and two
    # members (one to change, one to remove), and one to delete.
    shared = await m.ok("POST", "/api/workspaces", {"name": f"Shared{tag}"})
    ids["workspace_id"] = shared["id"]
    invites = f"/api/workspaces/{shared['id']}/invites"
    ids["invite_id"] = (await m.ok("POST", invites, {"note": f"Invite{tag}"}))["id"]
    for key in ("member_id", "member2_id"):
        joiner = await member(database, f"joiner{tag.lower()}")
        code = (await m.ok("POST", invites, {}))["code"]
        await joiner.ok("POST", f"/api/workspace-invites/{code}/accept")
        ids[key] = (await joiner.ok("GET", "/api/auth/me"))["id"]
    ids["doomed_workspace"] = (await m.ok("POST", "/api/workspaces", {"name": "Doomed"}))["id"]
    # Lists of the latest edits show this person again, not only the import's.
    await m.ok("PATCH", f"/api/people/{ids['person_id']}", {"biography": f"Bio{tag}"})
    return ids


# A route whose control would spoil another's, or that removes its row, gets its own.
def _merge_body(i: dict) -> dict:
    """A merge with the pick of its families' disagreement: the kid adopted by ``into``."""

    choice = {
        "family_id": i["family_id"],
        "child_id": i["child_id"],
        "parent_id": i["parent_id"],
        "relation": "adopted",
    }
    return {"into": i["into"], "relations": [choice]}


def _own(route: str, **names: str) -> tuple[str, dict[str, str]]:
    return route, names


SEPARATE = dict(
    [
        _own("POST /api/families/{family_id}/children", person_id="new_child_id"),
        _own(
            "PATCH /api/families/{family_id}/children/{person_id}",
            family_id="family2_id",
            person_id="kid2_id",
        ),
        _own(
            "DELETE /api/families/{family_id}/children/{person_id}",
            family_id="family2_id",
            person_id="kid2_id",
        ),
        _own("POST /api/places/{place_id}/merge", place_id="place_merged"),
        _own(
            "POST /api/people/{person_id}/merge",
            person_id="merged_from",
            into="merged_into",
            family_id="merged_family",
            child_id="merged_kid",
            parent_id="merged_into",
        ),
        _own(
            "POST /api/people/{person_id}/merge-preview",
            person_id="merge_from",
            into="merge_into",
            family_id="merge_family",
            child_id="merge_kid",
            parent_id="merge_into",
        ),
        _own("POST /api/people/{person_id}/not-duplicate", person_id="merge_from"),
        _own("POST /api/people/{person_id}/not-needed", person_id="merge_from"),
        _own("POST /api/media/{media_id}/links", media_id="media2_id"),
        _own("DELETE /api/people/{person_id}", person_id="doomed_person"),
        _own("DELETE /api/families/{family_id}", family_id="doomed_family"),
        _own("DELETE /api/events/{event_id}", event_id="doomed_event"),
        _own("DELETE /api/repositories/{repository_id}", repository_id="doomed_repository"),
        _own("DELETE /api/sources/{source_id}", source_id="doomed_source"),
        _own("DELETE /api/citations/{citation_id}", citation_id="doomed_citation"),
        _own("DELETE /api/media/{media_id}", media_id="doomed_media"),
        _own("DELETE /api/places/{place_id}", place_id="doomed_place"),
        _own("POST /api/imports/{import_id}/encoding", import_id="import_review"),
        _own("DELETE /api/imports/{import_id}", import_id="import_review"),
        _own(
            "DELETE /api/media/{media_id}/links/{link_id}", media_id="media3_id", link_id="link3_id"
        ),
        _own("PATCH /api/name-forms/patronymics/{rule_id}", rule_id="pat_rule"),
        _own("DELETE /api/name-forms/patronymics/{rule_id}", rule_id="pat_rule"),
        _own("PATCH /api/name-forms/surnames/{rule_id}", rule_id="sur_rule"),
        _own("DELETE /api/name-forms/surnames/{rule_id}", rule_id="sur_rule"),
        _own("DELETE /api/workspaces/{workspace_id}", workspace_id="doomed_workspace"),
        _own("DELETE /api/workspaces/{workspace_id}/members/{member_id}", member_id="member2_id"),
    ]
)
# B's twin of a row only A's control needs fresh: no read B makes returns it, and the
# kit probe (backend-kit 1.14+) refuses a foreign id B never sees (it may not exist).
# A's refusal is the same for B's long-lived row, which the probe leaves untouched.
SEEN_BY_B = {
    "DELETE /api/events/{event_id}": {"event_id": "event_id"},
    "DELETE /api/families/{family_id}": {"family_id": "family_id"},
    "PATCH /api/families/{family_id}/children/{person_id}": {"family_id": "family_id"},
    "DELETE /api/families/{family_id}/children/{person_id}": {"family_id": "family_id"},
    "POST /api/people/{person_id}/merge": {"family_id": "family_id"},
    "POST /api/people/{person_id}/merge-preview": {"family_id": "family_id"},
}
# The export's HEAD names the moment it was written.
_EXPORT_TIME = re.compile(r"\n1 DATE [^\n]*\n2 TIME [0-9:]+")


async def in_personal(m: Member) -> Member:
    """``m`` sending its personal workspace: with a shared one too, the header is required."""

    return replace(m, workspace=(await m.ok("GET", "/api/auth/me"))["default_workspace_id"])


async def test_no_route_tells_another_workspace_apart_from_nothing(api_database, stores, today):
    # An install from before 0026_instance_admin: every account makes invites.
    async with api_database.session_factory() as db:
        await everyone_creates_invites(db)
    alice = await in_personal(await member(api_database, "alice"))
    bob = await in_personal(await member(api_database, "bob"))
    a = await seed(alice, "Aaa", api_database, stores)
    b = await seed(bob, "Bbb", api_database, stores)
    from app.main import app

    # The lists the probe reads as A do hold B's rows: a leak there would show.
    mine = await bob.ok("GET", "/api/map/places")
    assert TOWN["Bbb"][0] in [row["latitude"] for row in mine["places"]]
    assert "GpsBbb" in [row["title"] for row in mine["photos"]]
    for path, marker in (
        ("/api/upcoming", "GivenBbb"),
        ("/api/dashboard", "GivenBbb"),
        ("/api/tree", "GivenBbb"),
        ("/api/imports", "FamilyBbb.ged"),
        ("/api/missing-media", "MissingBbb.jpg"),
    ):
        assert marker in json.dumps(await bob.ok("GET", path), ensure_ascii=False), path

    route_ids = {
        route: RouteIds(
            foreign={
                param: b[SEEN_BY_B.get(route, {}).get(param, key)] for param, key in names.items()
            },
            own={param: a[key] for param, key in names.items()},
        )
        for route, names in SEPARATE.items()
    }
    report = await run_cross_workspace_probes(
        app.openapi(),
        client_a=client(alice),
        client_b=client(bob),
        foreign_ids=b,
        own_ids=a,
        foreign_markers=[
            "GivenBbb",
            "TownBbb",
            str(TOWN["Bbb"][0]),
            str(TOWN["Bbb"][1]),
            "GpsBbb",
            "FamilyBbb.ged",
            "MissingBbb.jpg",
            "BookBbb",
            "ArchiveBbb",
            "PhotoBbb",
            "OstapBbb",
            "PageBbb",
            "NoteBbb",
            "invBbb",
            "tokBbb",
            "SharedBbb",
            "InviteBbb",
        ],
        shared_values={"name": "Ostap", "relation": "child"},
        route_ids=route_ids,
        normalize=lambda text: _EXPORT_TIME.sub("", text),
        bodies={
            "POST /api/me/close-family": lambda i: {"person_ids": [i["person_id"]]},
            "POST /api/people": lambda i: {
                "names": [name("New")],
                "birth": {"place_id": i["place_id"]},
            },
            "PATCH /api/people/{person_id}": BodyVariants(
                {"biography": "x"},
                lambda i: {
                    "names": [
                        {
                            "type": "birth",
                            "given": "X",
                            "citations": [{"source_id": i["source_id"]}],
                        }
                    ]
                },
                lambda i: {
                    "names": [
                        {
                            "type": "birth",
                            "given": "X",
                            "citations": [
                                {
                                    "source": {
                                        "title": "t",
                                        "repository_id": i["repository_id"],
                                        "place_id": i["place_id"],
                                    }
                                }
                            ],
                        }
                    ]
                },
            ),
            "POST /api/people/{person_id}/relatives": BodyVariants(
                lambda i: {"relation": "parent", "person_id": i["relative_id"]},
                lambda i: {
                    "relation": "child",
                    "family_id": i["family_id"],
                    "person": {"names": [name("X")], "birth": {"place_id": i["place_id"]}},
                },
                lambda i: {
                    "relation": "child",
                    "other_parent_id": i["other_parent_id"],
                    "person": {"names": [name("Y")]},
                },
            ),
            "POST /api/people/{person_id}/merge": lambda i: _merge_body(i),
            "POST /api/people/{person_id}/merge-preview": lambda i: _merge_body(i),
            "POST /api/people/{person_id}/not-duplicate": lambda i: {"other": i["merge_into"]},
            "POST /api/people/{person_id}/not-needed": lambda _i: {"kind": "sex"},
            "PUT /api/people/{person_id}/portrait": lambda i: {
                "media_id": i["media_id"],
                "crop": {"x": 0, "y": 0, "w": 0.5, "h": 0.5},
            },
            "PATCH /api/families/{family_id}": lambda i: {
                "note": "x",
                "partner1_id": i["partner1_id"],
                "partner2_id": i["partner2_id"],
            },
            "POST /api/families": BodyVariants(
                lambda i: {"partner1_id": i["partner1_id"]},
                lambda i: {"partner2_id": i["partner2_id"]},
                lambda i: {"children": [{"person_id": i["person_id"]}]},
            ),
            "POST /api/families/{family_id}/children": lambda i: {"person_id": i["person_id"]},
            "PATCH /api/families/{family_id}/children/{person_id}": {"position": 0},
            "POST /api/events": BodyVariants(
                lambda i: {
                    "type": "residence",
                    "place_id": i["place_id"],
                    "participants": [{"person_id": i["person_id"]}],
                },
                lambda i: {"type": "marriage", "participants": [{"family_id": i["family_id"]}]},
                lambda i: {
                    "type": "residence",
                    "participants": [{"person_id": i["person_id"]}],
                    "citations": [{"source_id": i["source_id"]}],
                },
                lambda i: {
                    "type": "residence",
                    "participants": [{"person_id": i["person_id"]}],
                    "citations": [{"source": {"title": "t", "repository_id": i["repository_id"]}}],
                },
            ),
            "PATCH /api/events/{event_id}": BodyVariants(
                lambda i: {"note": "x", "place_id": i["place_id"]},
                lambda i: {
                    "participants": [
                        {"family_id": i["family_id"]},
                        {"person_id": i["person_id"], "role": "witness"},
                    ]
                },
                lambda i: {"citations": [{"source_id": i["source_id"]}]},
                lambda i: {
                    "citations": [{"source": {"title": "t", "repository_id": i["repository_id"]}}]
                },
            ),
            "POST /api/citations": BodyVariants(
                lambda i: {"source_id": i["source_id"], "person_name_id": i["person_name_id"]},
                lambda i: {"source_id": i["source_id"], "person_id": i["person_id"]},
                lambda i: {"source_id": i["source_id"], "event_id": i["event_id"]},
                lambda i: {"source_id": i["source_id"], "family_id": i["family_id"]},
                lambda i: {
                    "source_id": i["source_id"],
                    "family_id": i["family_id"],
                    "child_id": i["child_id"],
                },
                lambda i: {
                    "source": {
                        "title": "t",
                        "repository_id": i["repository_id"],
                        "place_id": i["place_id"],
                    },
                    "person_id": i["person_id"],
                },
            ),
            "PATCH /api/citations/{citation_id}": lambda i: {
                "page": "x",
                "source_id": i["source_id"],
            },
            "PATCH /api/media/{media_id}": lambda i: {"title": "x", "place_id": i["place_id"]},
            "POST /api/media/{media_id}/links": BodyVariants(
                lambda i: {"person_id": i["person_id"]},
                lambda i: {"event_id": i["event_id"]},
                lambda i: {"family_id": i["family_id"]},
                lambda i: {"source_id": i["source_id"]},
            ),
            "PATCH /api/media/{media_id}/links/{link_id}": {"position": 0},
            "PATCH /api/places/{place_id}": lambda i: {
                "note": "x",
                "parents": [{"parent_id": i["parent_id"]}],
            },
            "POST /api/places": lambda i: {
                "names": [{"name": "New"}],
                "parents": [{"parent_id": i["parent_id"]}],
            },
            "POST /api/places/{place_id}/merge": lambda i: {"into": i["into"]},
            "POST /api/places/{place_id}/merge-preview": lambda i: {"into": i["into"]},
            "PATCH /api/repositories/{repository_id}": {"note": "x"},
            "PATCH /api/sources/{source_id}": lambda i: {
                "note": "x",
                "repository_id": i["repository_id"],
                "place_id": i["place_id"],
            },
            "POST /api/sources": lambda i: {
                "title": "t",
                "repository_id": i["repository_id"],
                "place_id": i["place_id"],
            },
            "PUT /api/me/home-person": lambda i: {"person_id": i["person_id"]},
            "PATCH /api/name-forms/patronymics/{rule_id}": {"son": "x"},
            "PATCH /api/name-forms/surnames/{rule_id}": {"feminine": "x"},
            "POST /api/imports/{import_id}/encoding": {"encoding": None},
            "PATCH /api/workspaces/{workspace_id}": {"name": "Renamed"},
            "DELETE /api/workspaces/{workspace_id}": {"confirm_name": "Doomed"},
            "PATCH /api/workspaces/{workspace_id}/members/{member_id}": {"role": "viewer"},
            "POST /api/workspaces/{workspace_id}/invites": {"role": "viewer"},
        },
        excluded={
            "POST /api/auth/login": "signs in by name, no workspace id",
            "POST /api/auth/logout": "the caller's own session",
            "POST /api/auth/refresh": "the caller's own session",
            "POST /api/auth/register": "makes a new account and workspace",
            "POST /api/auth/revoke-all": "the caller's own sessions",
            "DELETE /api/auth/sessions/{session_id}": (
                "the caller's own browser sessions, kept per account, not per workspace"
            ),
            "POST /api/auth/password": "the caller's own password",
            "PATCH /api/auth/me": "the caller's own account",
            "PATCH /api/auth/preferences": (
                "the caller's own date and time preferences, kept per account; "
                "test_datetime_preferences_api: each account's own"
            ),
            **{
                route: (
                    "an instance invite is its creator's, in no workspace; its code is kept "
                    "hashed, so after the POST that makes it no response names it, and its "
                    "id would clash with the workspace invite's {invite_id}; "
                    "test_instance_parity revokes one by id"
                )
                for route in (
                    "DELETE /api/invites/by-id/{invite_id}",
                    "DELETE /api/invites/{code}",
                )
            },
            **{
                route: (
                    "Settings → Instance, the instance admin's, in no workspace; "
                    "test_instance_parity: anyone else is 403 admin_required"
                )
                for route in (
                    "PATCH /api/admin/users/{user_id}",
                    "DELETE /api/admin/users/{user_id}",
                    "POST /api/admin/users/{user_id}/disable",
                    "POST /api/admin/users/{user_id}/enable",
                    "POST /api/admin/users/{user_id}/password-reset",
                )
            },
            "POST /api/auth/password-reset": (
                "signs in with an admin's one-time reset code, no workspace id"
            ),
            "POST /api/auth/identities/{identity_id}/unlink": (
                "the caller's own single sign-on links, kept per account"
            ),
            **{
                route: (
                    "single sign-on by provider slug, no workspace id; off until OIDC_ISSUER "
                    "is set (test_instance_parity)"
                )
                for route in (
                    "GET /api/auth/oidc/{slug}/start",
                    "GET /api/auth/oidc/{slug}/callback",
                    "POST /api/auth/oidc/{slug}/link",
                )
            },
            "POST /api/auth/oidc/{slug}/backchannel-logout": (
                "the provider's signed logout token ends the sessions it names, in no "
                "workspace (backend-kit 2.25.0); off until OIDC_ISSUER is set"
            ),
            "GET /api/avatars/{user_id}/{version}": (
                "an account's picture, in no workspace; the version is its digest; "
                "test_instance_parity: who shares no workspace with it gets 404"
            ),
            "GET /api/search": (
                "takes no id, only text; test_search_api: each group finds its own "
                "workspace's rows only"
            ),
            "POST /api/imports/gedcom": "a raw upload; the kit probe sends JSON",
            "PUT /api/workspaces/{workspace_id}/avatar": (
                "a multipart upload the kit probe cannot send; "
                "test_workspace_management: another workspace's id is 404 workspace_not_found"
            ),
            "GET /api/workspaces/{workspace_id}/avatar/{version}": (
                "the version is the picture's digest, which the probe cannot know; "
                "test_workspace_management: a non-member is 404 avatar.not_found"
            ),
            **{
                route: (
                    "an invite link's code is the capability to join its workspace, by "
                    "design; test_workspace_management covers a used code"
                )
                for route in (
                    "GET /api/workspace-invites/{code}",
                    "POST /api/workspace-invites/{code}/accept",
                )
            },
            "PUT /api/notifications/preferences": (
                "the caller's own channels, quiet hours and time of the day's notices, kept "
                "per account; its from/to are times, not ids"
            ),
            **{
                route: (
                    "the caller's own notifications, in their account's inbox, read by user "
                    "only; backend-kit's tests: another account's is 404 notification.not_found"
                )
                for route in (
                    "POST /api/notifications/{notification_id}/read",
                    "POST /api/notifications/{notification_id}/unread",
                )
            },
            **{
                route: (
                    "the caller's own Web Push devices, kept per account; backend-kit's tests: "
                    "another account's is 404 push_device_not_found"
                )
                for route in (
                    "DELETE /api/push/devices/{device_id}",
                    "PATCH /api/push/devices/{device_id}",
                    "POST /api/push/devices/{device_id}/test",
                )
            },
            "POST /api/media": "multipart; the kit probe sends JSON",
            "POST /api/missing-media/files": "multipart; the kit probe sends JSON",
            "POST /api/missing-media/zip": "a raw ZIP; the kit probe sends JSON",
            "POST /api/missing-media/undecided/{media_id}": (
                "only a photo that waits for a choice, one of the missing files with its name; "
                "test_undecided_photos: another archive's is like one never made"
            ),
            "POST /api/events/{event_id}/preferred": (
                "a person or a family, each a principal of the event, and no event has both; "
                "test_preferred_of_another_workspace_is_like_one_never_made"
            ),
            **{
                route: (
                    "moves an import to a running job, and one runs per archive at a time, so "
                    "its control would block the other controls; "
                    "test_an_import_of_another_workspace_cannot_be_moved_on"
                )
                for route in (
                    "POST /api/imports/{import_id}/start",
                    "POST /api/imports/{import_id}/cancel",
                    "POST /api/imports/{import_id}/undo",
                )
            },
        },
    )
    assert report.problems == (), "\n".join(report.problems)
    assert len(report.probed) > 60, report.probed


# Tables with a workspace_id that are not WorkspaceOwnedMixin models (A-P3-4): each
# keyed by the workspace in its primary key, and every query names it by hand.
NOT_OWNED_MODELS = {
    "workspace_memberships": "backend-kit auth: who may open a workspace, read per user",
    "api_tokens": "backend-kit auth: a user's API tokens, each bound to one workspace",
    "source_counters": "one row per workspace (its primary key): the next source number",
    "home_people": "a member's own Home person, keyed by (workspace, user)",
    "close_people": "a member's own Close family, keyed by (workspace, user, person)",
    "tree_settings": "a member's own tree view settings, keyed by (workspace, user)",
    "notifications": (
        "backend-kit notifications: an account's own inbox, read by user_id only; leaving "
        "an archive forgets its rows"
    ),
    "daily_notice_state": "backend-kit daily notices: the day claimed, keyed by (user, workspace)",
    "merged_records": "merged ids, keyed by (workspace, kind, from_id); read with the workspace",
    "duplicate_dismissals": "dismissed pairs, keyed by (workspace, person1, person2)",
    "suggestion_dismissals": "Not needed answers, keyed by (workspace, person, kind)",
    "suggestion_groups_off": "the archive's Research suggestions switches, keyed by (workspace, group)",
    "archive_switches": "the archive's Settings switches (Upcoming), keyed by (workspace, switch)",
    "workspace_avatars": "backend-kit workspace_avatars: one picture per workspace (its key)",
    "workspace_invites": (
        "backend-kit workspace_management: an invite link is looked up by its code from "
        "outside the workspace"
    ),
}


async def test_every_workspace_table_is_owned_or_says_why():
    """A new table with a workspace_id must be a WorkspaceOwnedMixin model or be named
    above with the reason it is safe; a stale entry fails too."""

    from inator_backend_kit.workspace_testing import find_unscoped_workspace_tables

    import db.models  # noqa: F401  # registers every table
    from db.base import Base

    assert find_unscoped_workspace_tables(Base, global_tables=NOT_OWNED_MODELS) == []


async def test_preferred_of_another_workspace_is_like_one_never_made(api_database):
    """``preferred`` by hand (see ``excluded``): B's event, person or family answers
    A as an id never issued does, and B's claim stays as it was."""

    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    absent = "01a1556d-0000-7000-8000-000000000000"
    mine = await alice.person(name("Given"))
    mine_event = await alice.ok(
        "POST", "/api/events", {"type": "birth", "participants": [{"person_id": mine["id"]}]}
    )
    theirs = await bob.person(name("Given"))
    theirs_event = await bob.ok(
        "POST", "/api/events", {"type": "birth", "participants": [{"person_id": theirs["id"]}]}
    )
    for event_id, person_id in (
        (theirs_event["id"], mine["id"]),
        (mine_event["id"], theirs["id"]),
    ):
        foreign = await alice.call(
            "POST", f"/api/events/{event_id}/preferred", {"person_id": person_id}
        )
        swapped = {theirs_event["id"]: absent, theirs["id"]: absent}
        never = await alice.call(
            "POST",
            f"/api/events/{swapped.get(event_id, event_id)}/preferred",
            {"person_id": swapped.get(person_id, person_id)},
        )
        assert foreign[0] == never[0] and foreign[0] in (404, 422), (foreign, never)
        assert str(foreign[1]).replace(event_id, "?").replace(person_id, "?") == str(
            never[1]
        ).replace(absent, "?")
    assert (
        await alice.ok(
            "POST", f"/api/events/{mine_event['id']}/preferred", {"person_id": mine["id"]}
        )
    ) is not None
    # B's claim stays as it was.
    after = await bob.ok("GET", f"/api/events/{theirs_event['id']}")
    assert after["participants"] == theirs_event["participants"]


async def test_an_import_of_another_workspace_cannot_be_moved_on(api_database, stores):
    """Start, cancel and undo by hand (see ``excluded``): B's import answers A like
    one never made, and stays where it was."""

    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    absent = "01a1556d-0000-7000-8000-000000000000"
    done = await imported(bob, api_database, stores, ftb_bytes())
    status, waiting = await upload_gedcom(bob, ftb_bytes(), "second.ged")
    assert status == 201, waiting
    for action, job in (("start", waiting), ("undo", done)):
        theirs = await alice.call("POST", f"/api/imports/{job['id']}/{action}")
        never = await alice.call("POST", f"/api/imports/{absent}/{action}")
        assert (theirs[0], theirs[1]) == (never[0], never[1]) and theirs[0] == 404
    await bob.ok("POST", f"/api/imports/{waiting['id']}/start")
    theirs = await alice.call("POST", f"/api/imports/{waiting['id']}/cancel")
    never = await alice.call("POST", f"/api/imports/{absent}/cancel")
    assert (theirs[0], theirs[1]) == (never[0], never[1]) and theirs[0] == 404
    assert (await bob.ok("GET", f"/api/imports/{waiting['id']}"))["status"] == "queued"
    assert (await bob.ok("GET", f"/api/imports/{done['id']}"))["status"] == "done"
