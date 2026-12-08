"""The demo's portraits: what ``scripts.demo_photos`` keeps of Wikimedia
Commons (public domain and CC0 only, each with its credit), how it stops and
resumes, and what a reset makes of the cache."""

from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from PIL import Image

from app import config
from scripts import demo_photos
from scripts.demo_photos import FetchStopped, cached, fetch, file_key
from scripts.demo_reset import credit_text, portrait_crop, reset

API = "https://commons.wikimedia.org/w/api.php"


def _jpeg(size=(300, 400)) -> bytes:
    out = BytesIO()
    Image.new("RGB", size, "sienna").save(out, "JPEG")
    return out.getvalue()


def _page(name: str, licence: str, short: str, author: str = "<a href='x'>Unknown</a>") -> dict:
    slug = name.replace(" ", "_")
    return {
        "title": f"File:{name}",
        "imageinfo": [
            {
                "url": f"https://upload.wikimedia.org/wikipedia/commons/a/ab/{slug}",
                "thumburl": f"https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/{slug}/800px-{slug}",
                "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{slug}",
                "extmetadata": {
                    "License": {"value": licence},
                    "LicenseShortName": {"value": short},
                    "Artist": {"value": author},
                },
            }
        ],
    }


class _Commons:
    """Commons as httpx sees it: the API's pages, then each rendering."""

    def __init__(self, pages: list[dict], picture: bytes | None = None, status: int = 200):
        self.pages = pages
        self.picture = picture if picture is not None else _jpeg()
        self.status = status
        self.asked: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(str(request.url))
        if request.url.host == "commons.wikimedia.org":
            titles = parse_qs(urlsplit(str(request.url)).query)["titles"][0].split("|")
            pages = [one for one in self.pages if one["title"] in titles]
            pages += [
                {"title": title, "missing": True}
                for title in titles
                if title not in {one["title"] for one in pages}
            ]
            return httpx.Response(200, json={"query": {"pages": pages}})
        return httpx.Response(self.status, content=self.picture)

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self))


def _fetch(cache: Path, commons: _Commons, names: list[str]) -> dict[str, int]:
    return fetch(
        cache, names, sleep=lambda _s: None, log=lambda _m: None, client_factory=commons.client
    )


def test_it_keeps_public_domain_and_cc0_with_their_credit_and_refuses_the_rest(tmp_path):
    commons = _Commons(
        [
            _page(
                "Lesya Ukrainka 1901.jpg", "pd", "Public domain", "Unknown author Unknown author"
            ),
            _page("Ivan Trush.jpg", "cc0", "CC0"),
            _page("FDR 1944 Color Portrait.jpg", "cc-by-2.0", "CC BY 2.0", "Leon Perskie"),
        ]
    )
    names = [
        "Lesya_Ukrainka_1901.jpg",
        "Ivan Trush.jpg",
        "FDR 1944 Color Portrait.jpg",
        "Gone.jpg",
    ]
    counts = _fetch(tmp_path, commons, names)
    assert counts == {"fetched": 2, "missing": 1, "refused": 1, "cached": 0}

    data, credit = cached(tmp_path, "Lesya Ukrainka 1901.jpg")
    assert data == commons.picture
    assert credit == {
        "file": "Lesya Ukrainka 1901.jpg",
        "author": "Unknown author",
        "licence": "Public domain",
        "licence_url": None,
        "source": "https://commons.wikimedia.org/wiki/File:Lesya_Ukrainka_1901.jpg",
    }
    assert cached(tmp_path, "FDR 1944 Color Portrait.jpg") is None
    refused = json.loads(
        (tmp_path / f"{file_key('FDR 1944 Color Portrait.jpg')}.refused").read_text()
    )
    assert "CC BY 2.0" in refused["reason"]
    # The renderings come from Commons' own hosts, the 800 px one.
    assert all("800px-" in url for url in commons.asked if "upload.wikimedia.org" in url)
    # Nothing is asked for again: every file is settled.
    again = _Commons([])
    assert _fetch(tmp_path, again, names) == {"fetched": 0, "missing": 0, "refused": 0, "cached": 4}
    assert again.asked == []


@pytest.mark.parametrize(
    ("status", "picture"),
    [(429, b"slow down"), (200, b"<html>not a picture</html>")],
)
def test_an_unexpected_answer_stops_the_run_keeping_what_it_has(tmp_path, status, picture):
    commons = _Commons([_page("Lesya Ukrainka 1901.jpg", "pd", "Public domain")], picture, status)
    with pytest.raises(FetchStopped):
        _fetch(tmp_path, commons, ["Lesya Ukrainka 1901.jpg"])
    assert cached(tmp_path, "Lesya Ukrainka 1901.jpg") is None
    # Resumed later, it asks again.
    good = _Commons([_page("Lesya Ukrainka 1901.jpg", "pd", "Public domain")])
    assert _fetch(tmp_path, good, ["Lesya Ukrainka 1901.jpg"])["fetched"] == 1


def test_a_picture_the_app_would_not_take_is_refused(tmp_path):
    commons = _Commons([_page("Broken.jpg", "pd", "Public domain")], b"\xff\xd8\xff" + b"\0" * 64)
    assert _fetch(tmp_path, commons, ["Broken.jpg"])["refused"] == 1
    assert cached(tmp_path, "Broken.jpg") is None


def test_a_rendering_named_outside_commons_is_never_fetched(tmp_path):
    page = _page("Lesya Ukrainka 1901.jpg", "pd", "Public domain")
    page["imageinfo"][0]["thumburl"] = "https://example.com/elsewhere.jpg"
    commons = _Commons([page])
    with pytest.raises(FetchStopped, match="outside its own hosts"):
        _fetch(tmp_path, commons, ["Lesya Ukrainka 1901.jpg"])
    assert not any("example.com" in url for url in commons.asked)


def test_a_portrait_is_the_top_square_of_a_tall_picture():
    assert portrait_crop(300, 400) == {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.75}
    assert portrait_crop(400, 300) == {"x": 0.125, "y": 0.0, "w": 0.75, "h": 1.0}


@pytest.mark.asyncio
async def test_a_reset_gives_each_cached_person_their_portrait_with_its_credit(
    api_database, stores, tmp_path, monkeypatch: pytest.MonkeyPatch
):
    from tests.family_support import Member
    from tests.test_demo_reset import SEED, _in_first_archive, _visitor

    store, _archives = stores
    monkeypatch.setattr(config, "FAMILY_DEMO", True)
    lesia = next(p for p in SEED["archives"][0]["people"] if p["key"] == "Q298033")
    commons = _Commons([_page(lesia["image"], "pd", "Public domain", "Unknown author")])
    _fetch(tmp_path, commons, [lesia["image"]])
    monkeypatch.setattr(config, "FAMILY_DEMO_PHOTOS_DIR", str(tmp_path))

    counts = await reset(store=store, sessions=api_database.session_factory)
    assert counts["portraits"] == 1

    visitor: Member = await _in_first_archive(await _visitor())
    home = await visitor.ok("GET", "/api/me/home-person")
    person = await visitor.ok("GET", f"/api/people/{home['person']['id']}")
    assert person["portrait_url"]
    [photo] = person["media"]
    media = await visitor.ok("GET", f"/api/media/{photo['id']}")
    assert media["description"] == credit_text(cached(tmp_path, lesia["image"])[1])
    assert "Public domain" in media["description"]
    demo = await visitor.ok("GET", "/api/demo")
    assert [one["label"] for one in demo["credits"]] == [
        "Wikidata (CC0)",
        "Wikimedia Commons (public domain, CC0)",
    ]


def test_the_seed_names_commons_files_only_by_name():
    seed = json.loads(demo_photos.SEED_PATH.read_text(encoding="utf-8"))
    names = demo_photos.files(seed)
    assert names and all("/" not in name and not name.startswith("http") for name in names)


@pytest.mark.asyncio
async def test_below_the_disk_reserve_the_seed_loads_without_portraits(
    api_database, stores, tmp_path, monkeypatch: pytest.MonkeyPatch
):
    from inator_backend_kit import InsufficientStorageError

    from tests.test_demo_reset import SEED, _visitor

    store, _archives = stores
    monkeypatch.setattr(config, "FAMILY_DEMO", True)
    lesia = next(p for p in SEED["archives"][0]["people"] if p["key"] == "Q298033")
    _fetch(tmp_path, _Commons([_page(lesia["image"], "pd", "Public domain")]), [lesia["image"]])

    def full() -> None:
        raise InsufficientStorageError("storage.insufficient", "below the reserve")

    monkeypatch.setattr(store, "check_free_space", full)
    # An earlier reset added portraits; this one adds none and says so.
    (tmp_path / demo_photos.ADDED_MARK).write_text("1\n")
    counts = await reset(store=store, sessions=api_database.session_factory, photos=tmp_path)
    assert counts["portraits"] == 0 and counts["people"] > 0
    visitor = await _visitor()
    monkeypatch.setattr(config, "FAMILY_DEMO_PHOTOS_DIR", str(tmp_path))
    demo = await visitor.ok("GET", "/api/demo")
    assert [one["label"] for one in demo["credits"]] == ["Wikidata (CC0)"], "no portraits shown"


@pytest.mark.asyncio
async def test_a_cached_file_the_decoder_refuses_is_skipped_and_the_demo_opens(
    api_database, stores, tmp_path, monkeypatch: pytest.MonkeyPatch
):
    from tests.test_demo_reset import SEED, _in_first_archive, _visitor

    store, _archives = stores
    monkeypatch.setattr(config, "FAMILY_DEMO", True)
    lesia = next(p for p in SEED["archives"][0]["people"] if p["key"] == "Q298033")
    _fetch(tmp_path, _Commons([_page(lesia["image"], "pd", "Public domain")]), [lesia["image"]])
    # The cached file damaged after it was fetched.
    meta = json.loads((tmp_path / f"{file_key(lesia['image'])}.json").read_text())
    (tmp_path / meta["picture"]).write_bytes(b"\xff\xd8\xff" + b"\0" * 64)

    counts = await reset(store=store, sessions=api_database.session_factory, photos=tmp_path)
    assert counts["portraits"] == 0
    visitor = await _in_first_archive(await _visitor())
    home = await visitor.ok("GET", "/api/me/home-person")
    person = await visitor.ok("GET", f"/api/people/{home['person']['id']}")
    assert person["display_name"].startswith("Лариса") and not person["portrait_url"]
