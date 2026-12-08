"""The demo's portraits: fetched once from Wikimedia Commons into a cache on
the demo's host, then read from there by every reset (docs/administration/public-demo.md).

    python -m scripts.demo_photos

For each Commons file the seed (``scripts/demo/seed.json``) names as a
person's portrait (the file chosen by hand in its ``portrait_overrides``, by
Wikidata item, or else the item's ``P18``), asks Commons for the file's
licence and author, and keeps only public-domain and CC0 files: anything
else is remembered with the reason (``<key>.refused``) and never asked for
again, as is a file Commons no longer has (``<key>.missing``). A kept file is
fetched as Commons' ``WIDTH``-pixel rendering (a portrait for the app, not the
original scan) into ``FAMILY_DEMO_PHOTOS_DIR``, a persistent directory of the
host's (a Compose mount), with its credit beside it (``<key>.json``: the
file, its author, licence and source page). The pictures are never part of
this repository.

It runs once, by hand, when a demo is set up; a second run asks only for what
the first did not settle. Politely: one request at a time, ``DELAY_SECONDS``
apart, under a User-Agent naming this project and where to reach it; the
first answer that is neither what was asked for nor "missing" (a refusal, a
rate limit, a server error, a page that is no picture, a broken connection)
stops the run, keeping what it already has. Only pictures an upload would
take are kept: one over ``MAX_BYTES``, or one the app's photo decoder refuses,
is refused like a licence.

``scripts.demo_reset`` never fetches: it only reads this cache, and a person
whose portrait is not in it simply has none.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import sys
import time
from collections.abc import Callable, Iterable
from pathlib import Path

SEED_PATH = Path(__file__).resolve().parent / "demo" / "seed.json"
API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = (
    "familyinator3000-demo-photos/1.0 "
    "(https://gitea.misaka.ai/inator3000/familyinator3000; demo portraits, 1 request/s)"
)
DELAY_SECONDS = 1.0
WIDTH = 800
MAX_BYTES = 4 * 1024 * 1024
# Commons answers for this many files at once.
BATCH = 20
# Commons' own hosts: the API, and where it serves files and renderings.
HOSTS = ("commons.wikimedia.org", "upload.wikimedia.org", "thumb.wikimedia.org")
PICTURE_SIGNATURES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")


class FetchStopped(RuntimeError):
    """An answer that is neither what was asked for nor "missing": the run stops."""


def photos_dir() -> Path | None:
    """``FAMILY_DEMO_PHOTOS_DIR``, or ``None`` when it is not set."""

    from app import config

    return Path(config.FAMILY_DEMO_PHOTOS_DIR) if config.FAMILY_DEMO_PHOTOS_DIR else None


# Written by each reset that added portraits, removed by one that added none:
# GET /api/demo credits Commons only while the demo shows its pictures.
ADDED_MARK = ".portraits-added"


def file_key(file_name: str) -> str:
    """A Commons file's name in the cache: its title (spaces, not
    underscores) hashed, so no name from outside ever becomes a path."""

    title = file_name.replace("_", " ").strip()
    return hashlib.sha256(title.encode("utf-8")).hexdigest()[:24]


def portrait(person: dict, overrides: dict[str, str]) -> str | None:
    """The Commons file that is a seed person's portrait: the one chosen by
    hand for their item (the seed's ``portrait_overrides``), else their
    item's ``P18``. Either one is kept only if its licence passes."""

    return overrides.get(person["key"]) or person.get("image")


def files(seed: dict) -> list[str]:
    """Each Commons file the seed names as a portrait, once, in order."""

    overrides = seed.get("portrait_overrides", {})
    return sorted(
        {
            name
            for archive in seed["archives"]
            for person in archive["people"]
            if (name := portrait(person, overrides))
        }
    )


def is_free(metadata: dict) -> bool:
    """Public domain or CC0, as Commons' licence templates say."""

    licence = (metadata.get("License", {}).get("value") or "").strip().lower()
    return licence == "cc0" or licence == "pd" or licence.startswith("pd-")


def _text(metadata: dict, field: str) -> str:
    raw = metadata.get(field, {}).get("value") or ""
    words = html.unescape(re.sub(r"<[^>]+>", " ", raw)).split()
    # Commons repeats a template's visible and hidden text: «Unknown author Unknown author».
    half = len(words) // 2
    if half and len(words) % 2 == 0 and words[:half] == words[half:]:
        words = words[:half]
    return " ".join(words)


def credit(file_name: str, info: dict) -> dict:
    """The credit a kept file is shown with: author, licence, source page."""

    metadata = info.get("extmetadata", {})
    return {
        "file": file_name.replace("_", " "),
        "author": _text(metadata, "Artist") or "Unknown author",
        "licence": _text(metadata, "LicenseShortName") or "Public domain",
        "licence_url": _text(metadata, "LicenseUrl") or None,
        "source": info["descriptionurl"],
    }


def cached(cache: Path, file_name: str) -> tuple[bytes, dict] | None:
    """The cached rendering of a Commons file and its credit, or ``None``:
    never a request."""

    key = file_key(file_name)
    try:
        meta = json.loads((cache / f"{key}.json").read_text(encoding="utf-8"))
        data = (cache / meta["picture"]).read_bytes()
    except OSError, ValueError, KeyError:
        return None
    return (data, meta["credit"]) if data else None


def _write_atomic(path: Path, data: bytes) -> None:
    partial = path.with_name(f".{path.name}.part")
    partial.write_bytes(data)
    os.replace(partial, path)


def _settled(cache: Path, key: str) -> bool:
    return any((cache / f"{key}{mark}").exists() for mark in (".json", ".missing", ".refused"))


def _refuse(cache: Path, key: str, file_name: str, reason: str, log) -> None:
    _write_atomic(
        cache / f"{key}.refused",
        json.dumps({"file": file_name, "reason": reason}, ensure_ascii=False).encode(),
    )
    log(f"demo photos: {file_name} refused: {reason}")


def _own_host(url: str) -> str:
    from urllib.parse import urlsplit

    host = urlsplit(url).hostname or ""
    if urlsplit(url).scheme != "https" or host not in HOSTS:
        raise FetchStopped(f"Commons named a file outside its own hosts: {url}")
    return url


def fetch(
    cache: Path,
    names: Iterable[str],
    *,
    api: str = API,
    delay: float = DELAY_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = print,
    client_factory: Callable[[], object] | None = None,
) -> dict[str, int]:
    """Settle each file not yet settled in ``cache``; the counts of what was
    fetched, missing, refused and already there. ``FetchStopped`` on the
    first answer that is neither what was asked for nor "missing"."""

    import httpx

    from app.application.errors import InvalidInputError
    from app.application.media import decode

    cache.mkdir(parents=True, exist_ok=True)
    counts = {"fetched": 0, "missing": 0, "refused": 0, "cached": 0}
    todo = []
    for name in names:
        if _settled(cache, file_key(name)):
            counts["cached"] += 1
        else:
            todo.append(name)
    asked = False

    def get(client, url: str, **params):
        nonlocal asked
        if asked:
            sleep(delay)
        asked = True
        try:
            return client.get(url, params=params or None)
        except httpx.HTTPError as error:
            raise FetchStopped(f"{url}: {error.__class__.__name__}: {error}") from error

    factory = client_factory or (
        lambda: httpx.Client(headers={"user-agent": USER_AGENT}, timeout=60, follow_redirects=False)
    )
    with factory() as client:
        for start in range(0, len(todo), BATCH):
            batch = todo[start : start + BATCH]
            titles = {f"File:{name.replace('_', ' ')}": name for name in batch}
            response = get(
                client,
                api,
                action="query",
                format="json",
                formatversion="2",
                prop="imageinfo",
                iiprop="url|extmetadata|mime|size",
                iiurlwidth=str(WIDTH),
                iiextmetadatafilter="Artist|LicenseShortName|License|LicenseUrl",
                titles="|".join(titles),
            )
            if response.status_code != 200:
                raise FetchStopped(f"{api}: HTTP {response.status_code}")
            try:
                answer = response.json()["query"]
            except (ValueError, KeyError) as error:
                raise FetchStopped(f"{api}: no query in the answer") from error
            renamed = {one["to"]: one["from"] for one in answer.get("normalized", [])}
            for page in answer.get("pages", []):
                name = titles.get(page["title"]) or titles.get(renamed.get(page["title"], ""))
                if name is None:
                    raise FetchStopped(f"{api}: answered for {page['title']!r}, never asked")
                key = file_key(name)
                if page.get("missing") or not page.get("imageinfo"):
                    (cache / f"{key}.missing").touch()
                    counts["missing"] += 1
                    continue
                info = page["imageinfo"][0]
                metadata = info.get("extmetadata", {})
                if not is_free(metadata):
                    licence = _text(metadata, "LicenseShortName") or "no licence named"
                    _refuse(cache, key, name, f"licence {licence}: not public domain or CC0", log)
                    counts["refused"] += 1
                    continue
                url = _own_host(info.get("thumburl") or info["url"])
                picture = get(client, url)
                data = picture.content
                if picture.status_code != 200 or not data.startswith(PICTURE_SIGNATURES):
                    raise FetchStopped(
                        f"{url}: HTTP {picture.status_code}, "
                        f"{picture.headers.get('content-type', '?')}, {len(data)} bytes"
                    )
                refusal = f"over {MAX_BYTES} bytes" if len(data) > MAX_BYTES else None
                if refusal is None:
                    try:
                        decode.classify(data, "photo")
                    except InvalidInputError as refused:
                        refusal = str(refused)
                if refusal is not None:
                    _refuse(cache, key, name, refusal, log)
                    counts["refused"] += 1
                    continue
                extension = ".png" if data.startswith(PICTURE_SIGNATURES[0]) else ".jpg"
                _write_atomic(cache / f"{key}{extension}", data)
                meta = {"picture": f"{key}{extension}", "credit": credit(name, info)}
                _write_atomic(
                    cache / f"{key}.json",
                    json.dumps(meta, ensure_ascii=False, indent=1, sort_keys=True).encode(),
                )
                counts["fetched"] += 1
    return counts


def main() -> int:
    cache = photos_dir()
    if cache is None:
        print("demo photos: set FAMILY_DEMO_PHOTOS_DIR to the cache directory", file=sys.stderr)
        return 2
    seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    try:
        counts = fetch(cache, files(seed))
    except FetchStopped as stopped:
        print(f"demo photos: stopped, run it again to resume: {stopped}", file=sys.stderr)
        return 1
    print("demo photos: " + ", ".join(f"{value} {key}" for key, value in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
