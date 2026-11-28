"""Workspaces like thinginator's (backend-kit ``workspace_management``): an
account makes a shared archive and works in it beside its own, owners manage
members and invite links, a member who is not an owner manages nothing, and a
delete takes the archive's rows and files with it."""

from __future__ import annotations

from dataclasses import replace

import pytest

from tests.family_support import Member, member, name
from tests.gedcom_support import lines, run_worker
from tests.gedcom_support import upload as upload_gedcom
from tests.media_support import download, image_bytes, upload

pytestmark = pytest.mark.asyncio


async def shared(owner: Member, label: str = "Kovalenko archive") -> tuple[str, Member]:
    made = await owner.ok("POST", "/api/workspaces", {"name": label})
    return made["id"], replace(owner, workspace=made["id"])


async def joined(owner_in: Member, other: Member, role: str = "editor") -> Member:
    invite = await owner_in.ok(
        "POST", f"/api/workspaces/{owner_in.workspace}/invites", {"role": role}
    )
    await other.ok("POST", f"/api/workspace-invites/{invite['code']}/accept")
    return replace(other, workspace=owner_in.workspace)


async def test_a_new_workspace_is_its_own_archive_and_the_old_one_keeps_its_people(
    api_database,
):
    alice = await member(api_database, "alice")
    await alice.person(name("Personal", "Kept"))
    personal = (await alice.ok("GET", "/api/auth/me"))["default_workspace_id"]

    workspace_id, in_shared = await shared(alice)

    me = await alice.ok("GET", "/api/auth/me")
    assert {(one["name"], one["role"]) for one in me["workspaces"]} == {
        ("Personal", "owner"),
        ("Kovalenko archive", "owner"),
    }
    assert me["default_workspace_id"] == personal
    # Switching is the header: the new archive is empty and starts with the default
    # name-form rules, as a new account's own does.
    assert (await in_shared.ok("GET", "/api/people"))["items"] == []
    assert (await in_shared.ok("GET", "/api/name-forms"))["patronymics"]
    await in_shared.person(name("Shared", "Only"))
    in_personal = replace(alice, workspace=personal)
    assert [p["display_name"] for p in (await in_personal.ok("GET", "/api/people"))["items"]] == [
        "Personal Kept"
    ]
    assert [p["display_name"] for p in (await in_shared.ok("GET", "/api/people"))["items"]] == [
        "Shared Only"
    ]
    detail = await alice.ok("GET", f"/api/workspaces/{workspace_id}")
    assert detail["contents"]["people"] == 1
    assert detail["delete_blocked"] is None


async def test_an_editor_manages_no_member_and_no_invite_but_may_leave(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    carol = await member(api_database, "carol")
    workspace_id, in_shared = await shared(alice)
    bob_in = await joined(in_shared, bob)
    carol_in = await joined(in_shared, carol, role="viewer")
    carol_id = next(
        m["user_id"]
        for m in (await alice.ok("GET", f"/api/workspaces/{workspace_id}"))["members"]
        if m["role"] == "viewer"
    )

    # Bob works in the archive (an editor writes) ...
    await bob_in.person(name("Added", "ByBob"))
    # ... and manages nothing in it.
    for method, path, payload in (
        ("PATCH", f"/api/workspaces/{workspace_id}", {"name": "Mine now"}),
        ("PATCH", f"/api/workspaces/{workspace_id}/members/{carol_id}", {"role": "owner"}),
        ("DELETE", f"/api/workspaces/{workspace_id}/members/{carol_id}", None),
        ("POST", f"/api/workspaces/{workspace_id}/invites", {"role": "editor"}),
        ("DELETE", f"/api/workspaces/{workspace_id}", {"confirm_name": "Kovalenko archive"}),
    ):
        status, code, _ = await bob.refused(method, path, payload)
        assert (status, code) == (403, "workspace_owner_required"), (method, path)
    detail = await bob.ok("GET", f"/api/workspaces/{workspace_id}")
    assert detail["invites"] == []
    assert not any(m["can_remove"] or m["can_change_role"] for m in detail["members"])
    # A viewer writes nothing in the archive.
    status, _code, _ = await carol_in.refused("POST", "/api/people", {"names": [name("No")]})
    assert status == 403

    await bob.ok("DELETE", f"/api/workspaces/{workspace_id}/members/{bob_in_user(detail)}")
    assert workspace_id not in [
        w["id"] for w in (await bob.ok("GET", "/api/auth/me"))["workspaces"]
    ]
    status, _code, _ = await bob_in.refused("GET", "/api/people")
    assert status in (403, 404)


def bob_in_user(detail: dict) -> str:
    return next(m["user_id"] for m in detail["members"] if m["you"])


async def test_the_only_owner_keeps_the_workspace_and_a_personal_one_stays(api_database):
    alice = await member(api_database, "alice")
    personal = (await alice.ok("GET", "/api/auth/me"))["default_workspace_id"]
    workspace_id, _in_shared = await shared(alice)
    me = bob_in_user(await alice.ok("GET", f"/api/workspaces/{workspace_id}"))

    status, code, _ = await alice.refused("DELETE", f"/api/workspaces/{workspace_id}/members/{me}")
    assert (status, code) == (409, "workspace_last_owner")
    status, code, _ = await alice.refused(
        "DELETE", f"/api/workspaces/{personal}", {"confirm_name": "Personal"}
    )
    assert (status, code) == (409, "workspace_personal")


async def test_a_delete_takes_the_rows_and_the_files_and_waits_for_an_import(api_database, stores):
    alice = await member(api_database, "alice")
    workspace_id, in_shared = await shared(alice, "Doomed")
    await in_shared.person(name("Gone", "Soon"))
    status, item = await upload(in_shared, image_bytes(), "photo.png")
    assert status == 201, item
    folder = stores[0].root / workspace_id.replace("-", "")
    assert any(folder.iterdir())

    # While an import is under way the archive is read-only, and stays.
    status, job = await upload_gedcom(in_shared, lines("0 @I1@ INDI", "1 NAME A /B/").encode())
    assert status == 201, job
    await in_shared.ok("POST", f"/api/imports/{job['id']}/start")
    status, code, _ = await alice.refused(
        "DELETE", f"/api/workspaces/{workspace_id}", {"confirm_name": "Doomed"}
    )
    assert (status, code) == (409, "import.in_progress")
    await in_shared.ok("POST", f"/api/imports/{job['id']}/cancel")
    await run_worker(api_database, stores[1], stores[0])

    status, code, _ = await alice.refused(
        "DELETE", f"/api/workspaces/{workspace_id}", {"confirm_name": "doomed"}
    )
    assert (status, code) == (400, "workspace_confirm_mismatch")
    # An upload left in the workspace's import folder goes with it too.
    uploads = stores[1].root / workspace_id.replace("-", "")
    uploads.mkdir(parents=True, exist_ok=True)
    (uploads / "left-behind.upload").write_bytes(b"0 HEAD")
    await alice.ok("DELETE", f"/api/workspaces/{workspace_id}", {"confirm_name": "Doomed"})

    assert workspace_id not in [
        w["id"] for w in (await alice.ok("GET", "/api/auth/me"))["workspaces"]
    ]
    assert not folder.exists()
    assert not uploads.exists()
    status, _code, _ = await in_shared.refused("GET", "/api/people")
    assert status in (403, 404)


async def test_a_used_invite_link_is_not_good_again(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    carol = await member(api_database, "carol")
    _workspace_id, in_shared = await shared(alice)
    invite = await in_shared.ok("POST", f"/api/workspaces/{in_shared.workspace}/invites", {})

    preview = await bob.ok("GET", f"/api/workspace-invites/{invite['code']}")
    assert (preview["workspace_name"], preview["role"]) == ("Kovalenko archive", "editor")
    await bob.ok("POST", f"/api/workspace-invites/{invite['code']}/accept")
    status, code, _ = await carol.refused("POST", f"/api/workspace-invites/{invite['code']}/accept")
    assert (status, code) == (404, "workspace_invite_not_found")


async def put_avatar(m: Member, workspace_id: str) -> tuple[int, dict]:
    import json

    from tests.app_http import app_request_raw
    from tests.media_support import multipart

    body, content_type = multipart(
        [(image_bytes(size=(256, 256)), "a.png")],
        {"crop_x": "0", "crop_y": "0", "crop_w": "1", "crop_h": "1"},
        content_type="image/png",
    )
    status, _headers, out = await app_request_raw(
        "PUT",
        f"/api/workspaces/{workspace_id}/avatar",
        body=body,
        content_type=content_type,
        headers={"authorization": f"Bearer {m.token}"},
        client_host=m.host,
    )
    return status, json.loads(out) if out else {}


async def test_a_workspace_picture_is_its_members_and_a_viewer_cannot_change_it(api_database):
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    carol = await member(api_database, "carol")
    workspace_id, in_shared = await shared(alice)
    await joined(in_shared, carol, role="viewer")

    status, body = await put_avatar(alice, workspace_id)
    assert status == 200, body
    url = body["avatar"]
    # Every member sees it in their workspace list; the picture is theirs to read.
    listed = {w["id"]: w["avatar"] for w in (await carol.ok("GET", "/api/auth/me"))["workspaces"]}
    assert listed[workspace_id] == url
    status, _headers, _picture = await download(carol, url)
    assert status == 200

    status, body = await put_avatar(carol, workspace_id)
    assert (status, body["detail"]["code"]) == (403, "workspace_read_only")
    # To anyone else the workspace does not exist.
    status, body = await put_avatar(bob, workspace_id)
    assert (status, body["detail"]["code"]) == (404, "workspace_not_found")
    status, code, _ = await bob.refused("GET", url)
    assert (status, code) == (404, "avatar.not_found")
