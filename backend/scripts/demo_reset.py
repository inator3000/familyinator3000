"""Reset a public demo to its seed (docs/administration/public-demo.md).

    python -m scripts.demo_reset

Refuses unless ``FAMILY_DEMO=1``, and refuses a database with any account
but the demo's, so it can never wipe a real archive. Then, in this order:
every row of the app's tables is deleted (the demo's sessions too: visitors
sign in again) and the stored files with them; the shared account (``demo``,
no instance admin) is made with its personal archive and a one-time
password; and ``scripts/demo/seed.json`` is loaded through the app's own API,
in process, as a browser would send it, so every rule the app checks holds
for the seed too. Its first archive is the account's personal one renamed,
and so the one a visitor's sign-in opens; each other one is a new archive
the account owns. Each gets its name settings, the tree's relation language,
its Home person and a Close family (the Home person's parents, siblings and
spouses). Only once everything is in does the
account take its public password: nobody signs in to a half-loaded demo, and
one whose load failed stays closed until the next reset. Running it again
gives the same data.

The seed is Wikidata's (CC0 1.0; ``scripts/demo/NOTICE``): each person's
facts cite their item at the revision the seed was built from.

Each person whose portrait ``scripts.demo_photos`` cached once
(``FAMILY_DEMO_PHOTOS_DIR``: public-domain and CC0 files from Wikimedia
Commons only; the seed's ``portrait_overrides`` before an item's ``P18``)
gets it as a photo linked to them, added on the server's side through the
app's own upload command (decoded, thumbnailed and recorded as an upload's
is; uploads themselves stay off in a demo), with its credit (author,
licence, source page) as the photo's description and a square from its top
as the person's portrait. The reset itself never fetches: a person whose
portrait is not cached has none, a cached file the decoder refuses is
skipped with a line on stderr, and with the file store below its disk
reserve the seed loads without portraits.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

SEED_PATH = Path(__file__).resolve().parent / "demo" / "seed.json"
WIKIDATA = "https://www.wikidata.org/"


class DemoResetRefused(RuntimeError):
    """The database is not a demo's: nothing was changed."""


def refuse_unless_demo() -> None:
    from app import config

    if not config.FAMILY_DEMO:
        raise DemoResetRefused(
            "FAMILY_DEMO is not 1: this is no demo instance, and its data stays as it is"
        )


async def _refuse_other_accounts(db) -> None:
    from sqlalchemy import func, select

    from app import config
    from db.models import User

    others = await db.scalar(
        select(func.count())
        .select_from(User)
        .where(func.lower(User.username) != config.FAMILY_DEMO_USERNAME)
    )
    if others:
        raise DemoResetRefused(
            f"this database has {others} account(s) besides {config.FAMILY_DEMO_USERNAME!r}: "
            "it is no demo's, and its data stays as it is"
        )


async def _wipe_and_make_account(sessions, password: str, store) -> tuple[UUID, UUID]:
    """Every row deleted, the stored files of every archive too, and the
    demo's account made with ``password``, a one-time one. The account's id
    and its personal archive's."""

    from inator_backend_kit.security import hash_password
    from sqlalchemy import select

    import db.models
    from app import config
    from app.transport.dependencies import provision_personal_workspace
    from db.base import Base
    from db.models import User, Workspace

    async with sessions() as db:
        await _refuse_other_accounts(db)
        archives = (await db.scalars(select(Workspace.id))).all()
        for table in reversed(Base.metadata.sorted_tables):
            if table.name != "kit_settings":
                await db.execute(table.delete())
        user = User(
            username=config.FAMILY_DEMO_USERNAME,
            password_hash=hash_password(password),
            is_admin=False,
        )
        db.add(user)
        await db.flush()
        workspace = await provision_personal_workspace(user, db)
        await db.commit()
        ids = (user.id, workspace.id)
    # Once the rows are gone: a failed unlink leaves a file, never a row without one.
    for archive in archives:
        store.remove_workspace(archive)
    return ids


def portrait_crop(width: int, height: int) -> dict:
    """The largest square of a picture, from its top on a tall one (faces
    are near the top of a portrait), centred on a wide one; in fractions."""

    side = min(width, height)
    w, h = side / width, side / height
    return {"x": (1 - w) / 2, "y": 0.0, "w": w, "h": h}


def credit_text(credit: dict) -> str:
    """«Wikimedia Commons: <file> · <author> · <licence> · <source page>»."""

    return " · ".join(
        (
            f"Wikimedia Commons: {credit['file']}",
            credit["author"],
            credit["licence"],
            credit["source"],
        )
    )


@dataclass
class _Portraits:
    """Adds a person's cached portrait as an uploaded photo is added, but on
    the server's side, and cuts their portrait from it. Never a request to
    Commons: only the cache is read."""

    sessions: Any
    store: Any
    cache: Path
    actor: UUID
    # The seed's portraits chosen by hand, taken before an item's P18.
    overrides: dict[str, str] = field(default_factory=dict)
    count: int = 0

    async def __call__(self, loader: _Loader, seed: dict, person: dict) -> None:
        from inator_backend_kit.context import OperationContext

        from app.application.errors import InvalidInputError
        from app.application.media import commands
        from app.contracts.media import MediaKind, MediaLinkIn
        from app.transport.dependencies import get_file_limits, mutation_uow_factory
        from scripts.demo_photos import cached, portrait

        name = portrait(seed, self.overrides)
        found = cached(self.cache, name) if name else None
        if found is None:
            return
        data, credit = found
        meta = commands.UploadMeta(
            kind=MediaKind.PHOTO,
            title=person["display_name"],
            link=MediaLinkIn(person_id=UUID(person["id"])),
        )
        async with self.sessions() as db:
            try:
                stored = await commands.upload_media(
                    [commands.Upload(file_name=credit["file"], data=data)],
                    meta,
                    OperationContext(actor_id=self.actor, workspace_id=UUID(loader.workspace)),
                    db,
                    mutation_uow_factory(db),
                    self.store,
                    get_file_limits(),
                )
            except InvalidInputError as refused:
                # One bad file in the cache must not keep the demo closed.
                print(
                    f"demo reset: skipped the cached portrait {credit['file']}: {refused}",
                    file=sys.stderr,
                )
                return
        media = stored.items[0]
        await loader.send("PATCH", f"/api/media/{media.id}", {"description": credit_text(credit)})
        await loader.send(
            "PUT",
            f"/api/people/{person['id']}/portrait",
            {"media_id": str(media.id), "crop": portrait_crop(media.width, media.height)},
        )
        self.count += 1


@dataclass
class _Loader:
    client: Any
    workspace: str = ""
    places: dict[str, str] = field(default_factory=dict)
    people: dict[str, dict] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)
    counts: dict[str, int] = field(
        default_factory=lambda: {"archives": 0, "people": 0, "families": 0, "places": 0}
    )

    async def send(self, method: str, path: str, body: Any = None) -> Any:
        headers = {"x-workspace-id": self.workspace} if self.workspace else {}
        response = await self.client.request(method, path, json=body, headers=headers)
        if response.status_code >= 300:
            raise RuntimeError(f"{method} {path}: {response.status_code} {response.text[:500]}")
        return response.json() if response.content else None

    async def archive(self, seed: dict, first: bool, personal: str) -> None:
        if first:
            self.workspace = personal
            await self.send("PATCH", f"/api/workspaces/{personal}", {"name": seed["name"]})
        else:
            self.workspace = ""
            made = await self.send("POST", "/api/workspaces", {"name": seed["name"]})
            self.workspace = str(made["id"])
        self.places, self.people, self.sources = {}, {}, {}
        await self.send("PATCH", "/api/name-settings", {"patronymics": seed["patronymics"]})
        await self.send("PATCH", "/api/me/tree-settings", {"relation_language": seed["lang"]})
        repository = await self.send(
            "POST",
            "/api/repositories",
            {"name": "Wikidata", "url": WIKIDATA, "note": "CC0 1.0"},
        )
        by_key = {place["key"]: place for place in seed["places"]}
        for key in by_key:
            await self.place(key, by_key)
        for person in seed["people"]:
            await self.person(person, repository["id"])
        for family in seed["families"]:
            await self.family(family)
        home = self.people[seed["home"]]["id"]
        await self.send("PUT", "/api/me/home-person", {"person_id": home})
        close = self.close_family(seed["home"], seed["families"])
        await self.send("POST", "/api/me/close-family", {"person_ids": close})
        self.counts["archives"] += 1

    async def place(self, key: str, by_key: dict[str, dict]) -> str:
        if key in self.places:
            return self.places[key]
        seed = by_key[key]
        parents = [
            {
                "parent_id": await self.place(one["parent"], by_key),
                **({"valid": {"text": one["valid"]}} if one.get("valid") else {}),
            }
            for one in seed["parents"]
        ]
        body = {
            "type": seed["type"],
            "names": [
                {
                    "name": one["name"],
                    "lang": one.get("lang"),
                    **({"valid": {"text": one["valid"]}} if one.get("valid") else {}),
                }
                for one in seed["names"]
            ],
            "parents": parents,
            "note": seed.get("note"),
        }
        if "latitude" in seed:
            body |= {"latitude": seed["latitude"], "longitude": seed["longitude"]}
        made = await self.send("POST", "/api/places", body)
        self.places[key] = made["id"]
        self.counts["places"] += 1
        return made["id"]

    async def source(self, person: dict, repository: str) -> str:
        item, title = person["source"]["item"], person["source"]["title"]
        made = await self.send(
            "POST",
            "/api/sources",
            {
                "title": title,
                "kind": "website",
                "repository_id": repository,
                "url": f"{WIKIDATA}wiki/{item}",
                "note": f"Wikidata item {item} (CC0 1.0), as of revision {self.revisions[item]}",
            },
        )
        self.sources[person["key"]] = made["id"]
        return made["id"]

    revisions: dict[str, int] = field(default_factory=dict)
    # The person's cached portrait, added to them once they are made.
    portraits: _Portraits | None = None

    def cite(self, citation: dict) -> dict:
        return {"source_id": self.sources[citation["person"]], "page": citation["page"]}

    async def person(self, seed: dict, repository: str) -> None:
        source = await self.source(seed, repository)
        vitals = {
            event["type"]: {
                **({"date": {"text": event["date"]}} if event.get("date") else {}),
                **({"place_id": self.places[event["place"]]} if event.get("place") else {}),
            }
            for event in seed["events"]
            if event["type"] in ("birth", "death")
        }
        body = {"names": seed["names"], "sex": seed["sex"], "living_override": False, **vitals}
        if seed.get("biography"):
            body["biography"] = seed["biography"]
        made = await self.send("POST", "/api/people", body)
        self.people[seed["key"]] = made
        self.counts["people"] += 1
        if self.portraits is not None:
            await self.portraits(self, seed, made)
        for name in made["names"]:
            await self.send(
                "POST",
                "/api/citations",
                {"source_id": source, "person_name_id": name["id"], "page": "labels and names"},
            )
        for event in seed["events"]:
            citations = [self.cite(one) for one in event["citations"]]
            if event["type"] in ("birth", "death"):
                vital = made.get(event["type"])
                for citation in citations:
                    await self.send(
                        "POST", "/api/citations", {**citation, "event_id": vital["event_id"]}
                    )
                continue
            await self.send(
                "POST",
                "/api/events",
                {
                    "type": event["type"],
                    **({"date": {"text": event["date"]}} if event.get("date") else {}),
                    **({"place_id": self.places[event["place"]]} if event.get("place") else {}),
                    "participants": [{"person_id": made["id"]}],
                    "citations": citations,
                },
            )

    async def family(self, seed: dict) -> None:
        partners = [self.people[key]["id"] for key in seed["partners"]]
        made = await self.send(
            "POST",
            "/api/families",
            {
                "partner1_id": partners[0] if partners else None,
                "partner2_id": partners[1] if len(partners) > 1 else None,
                "kind": seed["kind"],
                "children": [{"person_id": self.people[key]["id"]} for key in seed["children"]],
            },
        )
        self.counts["families"] += 1
        for citation in seed.get("citations", []):
            await self.send(
                "POST", "/api/citations", {**self.cite(citation), "family_id": made["id"]}
            )
        for event in seed["events"]:
            await self.send(
                "POST",
                "/api/events",
                {
                    "type": event["type"],
                    **({"date": {"text": event["date"]}} if event.get("date") else {}),
                    **({"place_id": self.places[event["place"]]} if event.get("place") else {}),
                    "participants": [{"family_id": made["id"]}],
                    "citations": [self.cite(one) for one in event["citations"]],
                },
            )

    def close_family(self, home: str, families: list[dict]) -> list[str]:
        """The Home person's parents, siblings and spouses."""

        close = {home}
        for family in families:
            if home in family["children"]:
                close |= set(family["partners"]) | set(family["children"])
            if home in family["partners"]:
                close |= set(family["partners"])
        return sorted(self.people[key]["id"] for key in close)


async def _open_to_visitors(sessions) -> None:
    """The public password on the demo's account, once the seed is in; the
    loader's own sign-in ends."""

    from inator_backend_kit.security import hash_password
    from sqlalchemy import delete, update

    from app import config
    from db.models import BrowserSession, User

    async with sessions() as db:
        await db.execute(delete(BrowserSession))
        await db.execute(
            update(User)
            .where(User.username == config.FAMILY_DEMO_USERNAME)
            .values(password_hash=hash_password(config.FAMILY_DEMO_PASSWORD))
        )
        await db.commit()


async def reset(
    seed_path: Path = SEED_PATH, *, store=None, sessions=None, photos: Path | None = None
) -> dict[str, int]:
    """Wipe the demo and load its seed, each person with their portrait from
    the cache ``photos`` (``FAMILY_DEMO_PHOTOS_DIR``) when it is there; the
    counts of what was loaded. ``sessions`` is the app's database (its session
    factory) unless given."""

    refuse_unless_demo()
    import httpx

    from app import config
    from app.infrastructure.file_store import get_file_store
    from app.main import app
    from app.transport.http.demo import loading
    from db.session import get_session
    from scripts.demo_photos import photos_dir

    sessions = sessions if sessions is not None else get_session()
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    # Until the seed is in, the account answers to a password nobody knows:
    # a visitor can neither sign in nor write into a half-loaded archive, and
    # a load that fails leaves it closed until the next reset.
    loading_password = secrets.token_urlsafe(24)
    store = store if store is not None else get_file_store()
    photos = photos if photos is not None else photos_dir()
    user, personal = await _wipe_and_make_account(sessions, loading_password, store)

    origin = config_origin()
    transport = httpx.ASGITransport(app=loading(app))
    async with httpx.AsyncClient(
        transport=transport, base_url=origin, headers={"origin": origin}, timeout=120
    ) as client:
        signed_in = await client.post(
            "/api/auth/login",
            json={"username": config.FAMILY_DEMO_USERNAME, "password": loading_password},
        )
        signed_in.raise_for_status()
        client.headers["authorization"] = f"Bearer {signed_in.json()['access_token']}"
        portraits = (
            _Portraits(sessions, store, photos, user, seed.get("portrait_overrides", {}))
            if _room_for(photos, store)
            else None
        )
        loader = _Loader(
            client,
            revisions={q: int(r) for q, r in seed["wikidata"].items()},
            portraits=portraits,
        )
        for index, archive in enumerate(seed["archives"]):
            await loader.archive(archive, index == 0, str(personal))
    await _open_to_visitors(sessions)
    added = portraits.count if portraits else 0
    _mark_portraits(photos, added)
    return {**loader.counts, "portraits": added}


def _mark_portraits(photos: Path | None, added: int) -> None:
    """Whether this reset added portraits, for the demo's credits."""

    from scripts.demo_photos import ADDED_MARK

    if photos is None:
        return
    mark = photos / ADDED_MARK
    try:
        if added:
            mark.write_text(f"{added}\n", encoding="utf-8")
        else:
            mark.unlink(missing_ok=True)
    except OSError as error:
        print(
            f"demo reset: could not record the portraits for the credits: {error}", file=sys.stderr
        )


def _room_for(photos: Path | None, store) -> bool:
    """Portraits to add and room for them: the store's disk reserve, checked
    once (an upload checks it before each file); below it, none are added."""

    from inator_backend_kit import InsufficientStorageError

    if not photos:
        return False
    try:
        store.check_free_space()
    except InsufficientStorageError:
        print("demo reset: the file store is below its disk reserve; no portraits", file=sys.stderr)
        return False
    return True


def config_origin() -> str:
    import os

    return os.environ["BROWSER_SESSION_PUBLIC_ORIGIN"].rstrip("/")


def main() -> int:
    try:
        counts = asyncio.run(reset())
    except DemoResetRefused as refused:
        print(f"demo reset refused: {refused}", file=sys.stderr)
        return 2
    print("demo reset: " + ", ".join(f"{value} {key}" for key, value in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
