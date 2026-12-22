"""Photos and scans as a client sees them, and what stays on disk: uploads
and the hostile-file set (thinginator3000's file store), links and their
order, portraits, delete policies, the gallery and workspace isolation.

Every test runs on a SQLite file (FK on) and, with
``INATOR_TEST_POSTGRES_URL``, on its own PostgreSQL database; each has its
own file store directory.
"""

from __future__ import annotations

from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from uuid import UUID

import pytest
from inator_backend_kit import DiskSpaceGuard
from PIL import Image, ImageOps

from app.application.media import decode
from app.infrastructure.file_store import DiskFileStore, get_file_store
from app.ports.files import FileLimits
from app.transport.dependencies import get_file_limits
from tests.app_http import app_request_raw
from tests.family_support import Member, member, name
from tests.media_support import (
    PDF,
    TEXT,
    decoded,
    download,
    image_bytes,
    lossless_jpeg,
    mpo_bytes,
    multiscan_jpeg,
    upload,
    upload_many,
)

pytestmark = pytest.mark.asyncio


class _Stats:
    def __init__(self, free: int) -> None:
        self.f_bavail = free
        self.f_frsize = 1


@pytest.fixture
def file_store(tmp_path: Path) -> Iterator[DiskFileStore]:
    """The app's file store in this test's own directory, plenty of space."""

    from app.main import app

    store = DiskFileStore(tmp_path / "family-files", DiskSpaceGuard(tmp_path, 0))
    app.dependency_overrides[get_file_store] = lambda: store
    try:
        yield store
    finally:
        app.dependency_overrides.pop(get_file_store, None)


@pytest.fixture
def file_limits() -> Iterator[dict]:
    """Change the deployment's file limits for one test: ``file_limits.update(...)``."""

    from app.main import app

    values = {"max_bytes": 25 * 1024 * 1024, "media_max": 20000, "upload_files_max": 10}
    app.dependency_overrides[get_file_limits] = lambda: FileLimits(**values)
    try:
        yield values
    finally:
        app.dependency_overrides.pop(get_file_limits, None)


def _stored(store: DiskFileStore, file_id: str) -> list[str]:
    """The variants on disk that belong to this media or portrait id."""

    return sorted(path.suffix for path in store.root.glob(f"*/{UUID(file_id).hex}.*"))


def _all_files(store: DiskFileStore) -> list[Path]:
    return sorted(
        path for path in store.root.rglob("*") if path.is_file() and ".multipart" not in str(path)
    )


def two_halves(size=(400, 300), fmt="PNG", exif_orientation: int | None = None) -> bytes:
    """Red on the left half, blue on the right (as stored)."""

    image = Image.new("RGB", size, "red")
    image.paste(Image.new("RGB", (size[0] // 2, size[1]), "blue"), (size[0] // 2, 0))
    out = BytesIO()
    if exif_orientation is not None:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        image.save(out, fmt, exif=exif)
    else:
        image.save(out, fmt)
    return out.getvalue()


async def _family(alice: Member) -> dict:
    mykola = await alice.person(name("Mykola", "Kovalenko"), sex="male")
    hanna = await alice.person(name("Hanna", "Kovalenko"), sex="female")
    family = await alice.ok(
        "POST",
        "/api/families",
        {"partner1_id": mykola["id"], "partner2_id": hanna["id"], "kind": "married"},
    )
    wedding = await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "marriage",
            "date": {"text": "1947"},
            "participants": [{"family_id": family["id"]}],
        },
    )
    s1 = await alice.ok("POST", "/api/sources", {"title": "Metric book", "kind": "church_record"})
    return {"mykola": mykola, "hanna": hanna, "family": family, "wedding": wedding, "s1": s1}


async def _photo(alice: Member, data: bytes | None = None, name_: str = "p.png", **fields):
    status, body = await upload(alice, data or image_bytes(), name_, **fields)
    assert status == 201, body
    return body


# -- uploads ---------------------------------------------------------------------


async def test_a_photo_round_trips_upright_without_metadata(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    # A phone photo: stored sideways with an EXIF orientation and a GPS tag.
    original = image_bytes("red", (640, 480), "JPEG", exif_orientation=6)

    status, photo = await upload(alice, original, "../../etc/IMG_0001.jpg")
    assert status == 201, photo
    assert (photo["kind"], photo["title"], photo["file_name"]) == (
        "photo",
        "IMG_0001",
        "IMG_0001.jpg",
    )
    assert photo["content_type"] == "image/jpeg"
    assert photo["size_bytes"] == len(original)
    assert (photo["width"], photo["height"]) == (480, 640)
    assert photo["links"] == []

    status, headers, body = await download(alice, photo["file_url"])
    assert status == 200
    assert body == original
    assert headers["content-type"] == "image/jpeg"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["content-security-policy"] == "default-src 'none'; sandbox"
    assert headers["cache-control"] == "private, no-cache"
    assert headers["content-disposition"].startswith('inline; filename="IMG_0001.jpg"')
    _, headers, _ = await download(alice, photo["file_url"] + "?download=true")
    assert headers["content-disposition"].startswith("attachment;")

    for url, size in ((photo["thumbnail_url"], (360, 480)), (photo["preview_url"], (480, 640))):
        status, headers, body = await download(alice, url)
        assert status == 200
        assert headers["content-type"] == "image/webp"
        variant = decoded(body)
        assert variant.format == "WEBP"
        assert variant.size == size  # upright
        assert not variant.getexif()  # no orientation, no GPS

    # Every stored name comes from the server's ids, under the workspace's directory.
    files = _all_files(file_store)
    assert {path.name for path in files} == {
        f"{UUID(photo['id']).hex}.{variant}" for variant in ("orig", "thumb", "preview")
    }
    assert all(path.parent.parent == file_store.root for path in files)


async def test_a_cached_photo_is_asked_for_again_and_never_outlives_the_session(
    api_database, file_store
) -> None:
    """The browser revalidates every photo read (``no-cache``); with the
    current ``ETag`` a signed-in client gets a bodiless 304, without credentials
    401 whatever it holds."""

    alice = await member(api_database, "alice")
    photo = await _photo(alice, image_bytes("red", (64, 48), "JPEG"), "a.jpg")
    for url in (photo["file_url"], photo["thumbnail_url"], photo["preview_url"]):
        status, headers, body = await download(alice, url)
        assert status == 200 and body
        assert headers["cache-control"] == "private, no-cache"
        etag = headers["etag"]

        async def again(tag: str, token: str | None = alice.token, url: str = url):
            auth = {"authorization": f"Bearer {token}"} if token else {}
            status, raw, body = await app_request_raw(
                "GET", url, headers={**auth, "if-none-match": tag}, client_host=alice.host
            )
            return status, {name.lower(): value for name, value in raw}, body

        status, headers, body = await again(etag)
        assert (status, body, headers["etag"]) == (304, b"", etag)
        assert (await again(f'W/{etag}, "other"'))[0] == 304
        assert (await again('"other"'))[0] == 200
        assert (await again(etag, token=None))[0] == 401
    # The attachment form is another representation (its own Content-Disposition).
    _, inline, _ = await download(alice, photo["file_url"])
    _, attached, _ = await download(alice, photo["file_url"] + "?download=true")
    assert inline["etag"] != attached["etag"]


class _CountingStore(DiskFileStore):
    """The app's store, counting the bytes its reads take off the disk."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.bytes_read = 0
        self.on_read = lambda: None

    def read(self, workspace_id, file_id, variant):
        data = super().read(workspace_id, file_id, variant)
        self.bytes_read += len(data or b"")
        return data

    def open(self, workspace_id, file_id, variant):
        stored = super().open(workspace_id, file_id, variant)
        if stored is not None:
            real_read, store = stored.handle.read, self

            class Handle:
                def read(self, size=-1):
                    store.on_read()
                    data = real_read(size)
                    store.bytes_read += len(data)
                    return data

                def close(self):
                    stored_handle.close()

            stored_handle = stored.handle
            object.__setattr__(stored, "handle", Handle())
        return stored


async def test_a_not_modified_answer_reads_no_file(api_database, tmp_path) -> None:
    """A browser revalidating a cached photo or portrait (every view, ``no-cache``)
    gets its 304 without the file being read off the disk; a request without
    the ETag still gets every byte."""

    from app.main import app

    store = _CountingStore(tmp_path / "family-files", DiskSpaceGuard(tmp_path, 0))
    app.dependency_overrides[get_file_store] = lambda: store
    try:
        alice = await member(api_database, "alice")
        person = await alice.person(name("Mykola", "Kovalenko"))
        photo = await _photo(alice, image_bytes("red", (100, 100)), "a.png", person_id=person["id"])
        portrait = await alice.ok(
            "PUT",
            f"/api/people/{person['id']}/portrait",
            {"media_id": photo["id"], "crop": {"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.5}},
        )
        urls = [photo["file_url"], photo["thumbnail_url"], photo["preview_url"]]
        for url in [*urls, portrait["portrait_url"]]:
            status, headers, full = await download(alice, url)
            assert status == 200 and full
            store.bytes_read = 0
            status, raw, body = await app_request_raw(
                "GET",
                url,
                headers={
                    "authorization": f"Bearer {alice.token}",
                    "if-none-match": headers["etag"],
                },
                client_host=alice.host,
            )
            assert (status, body) == (304, b"")
            assert store.bytes_read == 0, url
            assert {k.lower(): v for k, v in raw}["cache-control"] == "private, no-cache"
            store.bytes_read = 0
            status, _, body = await download(alice, url)
            assert (status, body) == (200, full)
            assert store.bytes_read == len(full)
    finally:
        app.dependency_overrides.pop(get_file_store, None)


async def test_no_database_transaction_waits_while_a_file_streams(api_database, tmp_path) -> None:
    """The bytes go out after the route returns, at the client's pace: the
    request's read transaction is released first, so a photo sent to a slow
    phone holds no transaction open (nor a pool connection in it)."""

    from app.main import app
    from app.transport.dependencies import get_db

    database = app.dependency_overrides[get_db]
    sessions = []

    async def _recorded_db():
        async for session in database():
            sessions.append(session)
            yield session

    store = _CountingStore(tmp_path / "family-files", DiskSpaceGuard(tmp_path, 0))
    in_transaction: list[bool] = []
    store.on_read = lambda: in_transaction.append(any(s.in_transaction() for s in sessions))
    app.dependency_overrides[get_file_store] = lambda: store
    app.dependency_overrides[get_db] = _recorded_db
    try:
        alice = await member(api_database, "alice")
        person = await alice.person(name("Mykola", "Kovalenko"))
        photo = await _photo(alice, image_bytes("red", (100, 100)), "a.png", person_id=person["id"])
        portrait = await alice.ok(
            "PUT",
            f"/api/people/{person['id']}/portrait",
            {"media_id": photo["id"], "crop": {"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.5}},
        )
        urls = [photo["file_url"], photo["thumbnail_url"], photo["preview_url"]]
        for url in [*urls, portrait["portrait_url"]]:
            sessions.clear()
            in_transaction.clear()
            status, _, body = await download(alice, url)
            assert status == 200 and body
            assert sessions and in_transaction, url
            assert not any(in_transaction), url
    finally:
        app.dependency_overrides[get_db] = database
        app.dependency_overrides.pop(get_file_store, None)


async def test_several_files_in_one_upload_are_linked_in_order(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    people = await _family(alice)
    mykola = people["mykola"]["id"]

    status, body = await upload_many(
        alice,
        [(image_bytes("red"), "wedding.png"), (image_bytes("green"), "uniform.jpg")],
        person_id=mykola,
    )
    assert status == 201, body
    titles = [item["title"] for item in body["items"]]
    assert titles == ["wedding", "uniform"]
    assert [item["links"][0]["target"] for item in body["items"]] == [
        {"kind": "person", "id": mykola, "label": "Mykola Kovalenko", "detail": None}
    ] * 2

    page = await alice.ok("GET", f"/api/people/{mykola}")
    assert [(m["title"], m["position"]) for m in page["media"]] == [("wedding", 0), ("uniform", 1)]
    assert page["media"][0]["thumbnail_url"] == body["items"][0]["thumbnail_url"]

    # A title sent with a single file is its title.
    status, scan = await upload(alice, PDF, "page.pdf", kind="scan", title="Metric book page, 1921")
    assert status == 201, scan
    assert (scan["title"], scan["kind"], scan["content_type"]) == (
        "Metric book page, 1921",
        "scan",
        "application/pdf",
    )
    assert (scan["thumbnail_url"], scan["preview_url"], scan["width"]) == (None, None, None)
    status, _, _ = await download(alice, f"/api/media/{scan['id']}/thumbnail")
    assert status == 404
    assert _stored(file_store, scan["id"]) == [".orig"]


@pytest.mark.parametrize(
    ("kind", "data", "file_name", "accepted"),
    [
        ("photo", PDF, "a.pdf", False),
        ("photo", TEXT, "a.txt", False),
        ("scan", PDF, "a.pdf", True),
        ("scan", TEXT, "a.txt", False),
        ("document", PDF, "a.pdf", True),
        ("document", TEXT, "a.txt", True),
        ("document", b"<html><script>alert(1)</script></html>", "a.txt", False),
        ("document", b'<svg xmlns="http://www.w3.org/2000/svg"/>', "a.svg", False),
        ("scan", b"PK\x03\x04" + b"\x00" * 64, "a.zip", False),
        ("document", b"\x7fELF\x02\x01\x01" + b"\x00" * 64, "a.jpg", False),
        ("photo", image_bytes(fmt="JPEG")[:200], "truncated.jpg", False),
        ("photo", image_bytes(size=(300, 300))[:300], "truncated.png", False),
        ("scan", image_bytes(fmt="WEBP"), "a.webp", True),
    ],
)
async def test_what_each_kind_accepts(
    api_database, file_store, kind, data, file_name, accepted
) -> None:
    alice = await member(api_database, "alice")
    status, body = await upload(alice, data, file_name, kind=kind)
    if accepted:
        assert status == 201, body
        return
    assert status == 422, body
    assert (body["detail"]["code"], body["detail"]["params"]) == (
        "file.unsupported_type",
        {"path": "file.0"},
    )
    assert _all_files(file_store) == []


async def test_one_refused_file_refuses_the_upload(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    status, body = await upload_many(
        alice, [(image_bytes(), "ok.png"), (b"<html></html>", "bad.html")]
    )
    assert status == 422, body
    assert body["detail"]["params"] == {"path": "file.1"}
    assert _all_files(file_store) == []
    assert (await alice.ok("GET", "/api/media"))["total"] == 0


async def test_upload_shape_errors(api_database, file_store, file_limits) -> None:
    alice = await member(api_database, "alice")
    status, body, _ = await alice.call("POST", "/api/media", {"x": 1})
    assert status == 415
    assert body["detail"]["code"] == "file.not_multipart"

    status, body = await upload_many(alice, [], kind="photo")
    assert status == 422
    assert body["detail"]["code"] == "file.missing"

    photo = image_bytes(size=(256, 256))
    file_limits["max_bytes"] = len(photo) - 1
    status, body = await upload(alice, photo, "big.png")
    assert status == 413
    assert body["detail"]["code"] == "file.too_large"
    assert body["detail"]["params"] == {"max_bytes": str(len(photo) - 1), "path": "file.0"}

    file_limits.update(max_bytes=25 * 1024 * 1024, upload_files_max=2)
    status, body = await upload_many(alice, [(image_bytes(), f"{n}.png") for n in range(3)])
    assert status == 413
    assert body["detail"]["code"] == "file.too_many"

    status, body = await upload(alice, image_bytes(), "a.png", kind="painting")
    assert status == 422
    status, body = await upload(alice, image_bytes(), "a.png", person_id="not-a-uuid")
    assert status == 422
    assert _all_files(file_store) == []


async def test_the_archive_holds_a_limited_number_of_media(
    api_database, file_store, file_limits
) -> None:
    alice = await member(api_database, "alice")
    file_limits["media_max"] = 2
    for _ in range(2):
        await _photo(alice)
    status, body = await upload(alice, image_bytes(), "a.png")
    assert status == 409
    assert (body["detail"]["code"], body["detail"]["params"]) == (
        "media.limit_reached",
        {"limit": "2"},
    )
    assert len(_all_files(file_store)) == 6  # two originals, thumbnails and previews


async def test_a_full_disk_refuses_uploads_and_portraits_with_507(
    api_database, file_store, tmp_path
) -> None:
    from app.main import app

    alice = await member(api_database, "alice")
    person = await alice.person(name("Микола"))
    kept = await _photo(alice, person_id=person["id"])
    before = _all_files(file_store)
    # 100 MiB free against a 512 MiB reserve.
    guard = DiskSpaceGuard(tmp_path, 512 * 1024 * 1024, statvfs=lambda _: _Stats(100 * 1024**2))
    store = DiskFileStore(tmp_path / "family-files", guard)
    app.dependency_overrides[get_file_store] = lambda: store
    try:
        for kind, data in (("photo", image_bytes()), ("scan", PDF)):
            status, body = await upload(alice, data, "x", kind=kind)
            assert status == 507, body
            assert body["detail"]["code"] == "insufficient_storage"
        # A portrait is written next to the photo it is cut from.
        square = {"media_id": kept["id"], "crop": {"x": 0, "y": 0, "w": 0.75, "h": 1}}
        path = f"/api/people/{person['id']}/portrait"
        assert (await alice.refused("PUT", path, square))[:2] == (507, "insufficient_storage")
        # Reads keep working.
        assert [item["id"] for item in (await alice.ok("GET", "/api/media"))["items"]] == [
            kept["id"]
        ]
    finally:
        app.dependency_overrides.pop(get_file_store, None)
    assert _all_files(store) == before


async def test_a_failed_commit_leaves_no_file_behind(api_database, file_store, monkeypatch) -> None:
    from app.transport.http import media_uploads

    alice = await member(api_database, "alice")
    real_factory = media_uploads.mutation_uow_factory

    class FailingCommit(Exception):
        pass

    def failing_factory(db):
        factory = real_factory(db)

        def make():
            uow = factory()

            async def commit():
                raise FailingCommit

            uow.commit = commit
            return uow

        return make

    monkeypatch.setattr(media_uploads, "mutation_uow_factory", failing_factory)
    for kind, data in (("photo", image_bytes()), ("scan", PDF)):
        with pytest.raises(FailingCommit):
            await upload(alice, data, "x.png", kind=kind)
    monkeypatch.undo()
    assert _all_files(file_store) == []
    assert (await alice.ok("GET", "/api/media"))["total"] == 0


async def test_an_upload_linked_to_a_missing_target_stores_nothing(
    api_database, file_store
) -> None:
    alice = await member(api_database, "alice")
    gone = await alice.person(name("Olha"))
    await alice.ok("DELETE", f"/api/people/{gone['id']}")
    status, body = await upload(alice, image_bytes(), "a.png", person_id=gone["id"])
    assert status == 404, body
    assert (body["detail"]["code"], body["detail"]["params"]) == (
        "person.not_found",
        {"path": "person_id"},
    )
    assert _all_files(file_store) == []


# -- decode safety ---------------------------------------------------------------


async def test_images_are_decoded_within_a_pixel_budget(
    api_database, file_store, monkeypatch
) -> None:
    """A PNG decodes whole and is held to the budget; a baseline JPEG decodes
    at preview scale, so the same size passes; a progressive one does not
    (the memory bound of one upload)."""

    alice = await member(api_database, "alice")
    monkeypatch.setitem(decode.MAX_DECODED_PIXELS, "PNG", 4_000_000)
    monkeypatch.setitem(decode.MAX_DECODED_PIXELS, "JPEG", 8_000_000)
    monkeypatch.setitem(decode.MAX_DECODED_PIXELS, "WEBP", 1_000_000)

    for data, file_name in (
        (image_bytes(size=(2400, 1800)), "big.png"),
        (image_bytes(size=(1200, 1000), fmt="WEBP"), "big.webp"),
    ):
        status, body = await upload(alice, data, file_name)
        assert status == 422, (file_name, body)
        assert body["detail"]["code"] == "file.unsupported_type"

    # 31 MP: decoded at 1/2 scale (3200×2400, 7.7 MP) for its preview.
    big = image_bytes(size=(6400, 4800), fmt="JPEG")
    photo = await _photo(alice, big, "big.jpg")
    assert (photo["width"], photo["height"]) == (6400, 4800)
    _, _, preview = await download(alice, photo["preview_url"])
    assert decoded(preview).size == (1600, 1200)
    _, _, thumbnail = await download(alice, photo["thumbnail_url"])
    assert decoded(thumbnail).size == (480, 360)

    # A JPEG whose first scan carries fewer components than the frame (a
    # progressive one, a baseline one with a scan per component) buffers its
    # coefficients at full size: its declared size counts.
    progressive = BytesIO()
    Image.new("RGB", (4000, 3000), "teal").save(progressive, "JPEG", progressive=True)
    for file_name, data in (
        ("progressive.jpg", progressive.getvalue()),
        ("multiscan.jpg", multiscan_jpeg(4000, 3000)),
    ):
        status, body = await upload(alice, data, file_name)
        assert status == 422, (file_name, body)
    await _photo(alice, multiscan_jpeg(1600, 1200), "small.jpg")

    # A lossless JPEG is never decoded: libjpeg would ignore the reduced scale.
    status, body = await upload(alice, lossless_jpeg(4000, 3000), "lossless.jpg")
    assert status == 422, body

    # A scan marker inside an APP segment (an EXIF thumbnail's) is not the image's.
    fake_scan = b"\xff\xe1\x00\x0aExif\xff\xda\x01\x01"
    await _photo(alice, big[:2] + fake_scan + big[2:], "app1.jpg")


async def test_a_decompression_bomb_is_refused_before_decoding(api_database, file_store) -> None:
    """A 1-bit PNG declaring 100 MP is a few kilobytes on the wire."""

    alice = await member(api_database, "alice")
    out = BytesIO()
    Image.new("1", (10_000, 10_000)).save(out, "PNG")
    assert len(out.getvalue()) < 100_000
    for kind in ("photo", "scan", "document"):
        status, body = await upload(alice, out.getvalue(), "bomb.png", kind=kind)
        assert status == 422, body
    assert _all_files(file_store) == []


async def test_a_jpeg_with_a_preview_frame_is_a_jpeg(api_database, file_store) -> None:
    """Cameras embed a preview image in an MP index: Pillow reads it as MPO."""

    alice = await member(api_database, "alice")
    photo = await _photo(alice, mpo_bytes(), "dsc.jpg")
    assert (photo["content_type"], photo["width"], photo["height"]) == ("image/jpeg", 1200, 900)


@pytest.mark.parametrize("orientation", range(1, 9))
async def test_every_exif_orientation_is_turned_upright(
    api_database, file_store, orientation
) -> None:
    """The thumbnail and the portrait both show the picture the way a viewer
    honouring the EXIF tag does."""

    alice = await member(api_database, "alice")
    person = await alice.person(name("Mykola"))
    data = two_halves((400, 300), "JPEG", exif_orientation=orientation)
    expected = ImageOps.exif_transpose(Image.open(BytesIO(data))).convert("RGB")
    photo = await _photo(alice, data, "o.jpg", person_id=person["id"])
    assert (photo["width"], photo["height"]) == expected.size

    _, _, thumbnail = await download(alice, photo["thumbnail_url"])
    small = decoded(thumbnail).convert("RGB")
    assert small.size == expected.size  # smaller than 480 px: never enlarged
    for fx, fy in ((0.1, 0.1), (0.9, 0.9), (0.1, 0.9), (0.9, 0.1)):
        want = expected.getpixel((int(fx * expected.width), int(fy * expected.height)))
        got = small.getpixel((int(fx * small.width), int(fy * small.height)))
        assert _close(got, want), (orientation, fx, fy, got, want)

    # A square from the upright top-left corner, a third of the width.
    side = expected.width / 3
    crop = {"x": 0, "y": 0, "w": 1 / 3, "h": side / expected.height}
    portrait = await alice.ok(
        "PUT", f"/api/people/{person['id']}/portrait", {"media_id": photo["id"], "crop": crop}
    )
    _, _, square = await download(alice, portrait["portrait_url"])
    rendered = decoded(square).convert("RGB")
    assert rendered.size == (256, 256)
    want = expected.getpixel((int(side / 2), int(side / 2)))
    assert _close(rendered.getpixel((128, 128)), want), (orientation, want)


def _close(a, b, tolerance: int = 60) -> bool:
    return all(abs(x - y) <= tolerance for x, y in zip(a, b, strict=True))


# -- links -----------------------------------------------------------------------


async def test_links_keep_an_order_within_each_target(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    people = await _family(alice)
    mykola = people["mykola"]["id"]
    ids = [
        (await _photo(alice, image_bytes(c), f"{c}.png"))["id"] for c in ("red", "green", "blue")
    ]
    for media_id in ids:
        await alice.ok("POST", f"/api/media/{media_id}/links", {"person_id": mykola})

    async def order() -> list[str]:
        page = await alice.ok("GET", f"/api/people/{mykola}")
        assert [m["position"] for m in page["media"]] == list(range(len(page["media"])))
        return [m["title"] for m in page["media"]]

    assert await order() == ["red", "green", "blue"]
    blue = await alice.ok("GET", f"/api/media/{ids[2]}")
    link = blue["links"][0]["id"]
    await alice.ok("PATCH", f"/api/media/{ids[2]}/links/{link}", {"position": 0})
    assert await order() == ["blue", "red", "green"]
    # Inserted at a position; the others move along.
    extra = await _photo(alice, image_bytes("white"), "white.png")
    await alice.ok("POST", f"/api/media/{extra['id']}/links", {"person_id": mykola, "position": 1})
    assert await order() == ["blue", "white", "red", "green"]
    # Removing one closes the gap; the media stays.
    red = await alice.ok("GET", f"/api/media/{ids[0]}")
    await alice.ok("DELETE", f"/api/media/{ids[0]}/links/{red['links'][0]['id']}")
    assert await order() == ["blue", "white", "green"]
    assert (await alice.ok("GET", f"/api/media/{ids[0]}"))["links"] == []
    # Deleting a media item closes its gaps too.
    await alice.ok("DELETE", f"/api/media/{extra['id']}")
    assert await order() == ["blue", "green"]

    # Once per target: the second link is a conflict that names the first.
    status, code, params = await alice.refused(
        "POST", f"/api/media/{ids[1]}/links", {"person_id": mykola}
    )
    assert (status, code, params["path"]) == (409, "media_link.duplicate", "person_id")


async def test_links_to_every_kind_of_target_and_their_labels(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    people = await _family(alice)
    photo = await _photo(alice, two_halves(), "wedding.png")
    path = f"/api/media/{photo['id']}/links"
    await alice.ok(
        "POST",
        path,
        {"person_id": people["mykola"]["id"], "region": {"x": 0, "y": 0, "w": 0.5, "h": 1}},
    )
    await alice.ok("POST", path, {"family_id": people["family"]["id"]})
    await alice.ok("POST", path, {"event_id": people["wedding"]["id"]})
    media = await alice.ok("POST", path, {"source_id": people["s1"]["id"]})
    targets = [(link["target"]["kind"], link["target"]["label"]) for link in media["links"]]
    assert targets == [
        ("person", "Mykola Kovalenko"),
        ("family", "Mykola Kovalenko & Hanna Kovalenko"),
        ("event", "Marriage · 1947"),
        ("source", "S1 · Metric book"),
    ]
    assert media["links"][2]["target"]["detail"] == "Mykola Kovalenko & Hanna Kovalenko"
    assert media["links"][0]["region"] == {"x": 0, "y": 0, "w": 0.5, "h": 1}

    # Each target's page carries its media.
    event = await alice.ok("GET", f"/api/events/{people['wedding']['id']}")
    family = await alice.ok("GET", f"/api/families/{people['family']['id']}")
    source = await alice.ok("GET", f"/api/sources/{people['s1']['id']}")
    for page in (event, family, source):
        assert [m["id"] for m in page["media"]] == [photo["id"]]
    person = await alice.ok("GET", f"/api/people/{people['mykola']['id']}")
    wedding = next(e for e in person["events"] if e["id"] == people["wedding"]["id"])
    assert [m["id"] for m in wedding["media"]] == [photo["id"]]

    # A region is a person's, on an image; one schema rule, two answers.
    status, _, _ = await alice.refused(
        "POST", path, {"source_id": people["s1"]["id"], "region": {"x": 0, "y": 0, "w": 1, "h": 1}}
    )
    assert status == 422
    status, _, _ = await alice.refused(
        "POST", path, {"person_id": people["hanna"]["id"], "event_id": people["wedding"]["id"]}
    )
    assert status == 422
    status, code, _ = await alice.refused(
        "PATCH",
        f"{path}/{media['links'][1]['id']}",
        {"region": {"x": 0, "y": 0, "w": 1, "h": 1}},
    )
    assert (status, code) == (422, "media_link.region_needs_person")
    pdf = await _photo(alice, PDF, "a.pdf", kind="scan")
    status, code, _ = await alice.refused(
        "POST",
        f"/api/media/{pdf['id']}/links",
        {"person_id": people["hanna"]["id"], "region": {"x": 0, "y": 0, "w": 1, "h": 1}},
    )
    assert (status, code) == (422, "media_link.region_needs_image")
    status, _, _ = await alice.refused(
        "POST",
        path,
        {"person_id": people["hanna"]["id"], "region": {"x": 0.6, "y": 0, "w": 0.5, "h": 1}},
    )
    assert status == 422


async def test_deleting_a_target_removes_its_links_not_the_media(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    people = await _family(alice)
    photo = await _photo(alice, two_halves(), "wedding.png")
    path = f"/api/media/{photo['id']}/links"
    for target in (
        {"person_id": people["mykola"]["id"]},
        {"family_id": people["family"]["id"]},
        {"event_id": people["wedding"]["id"]},
        {"source_id": people["s1"]["id"]},
    ):
        await alice.ok("POST", path, target)

    await alice.ok("DELETE", f"/api/events/{people['wedding']['id']}")
    await alice.ok("DELETE", f"/api/sources/{people['s1']['id']}")
    await alice.ok("DELETE", f"/api/families/{people['family']['id']}")
    left = await alice.ok("GET", f"/api/media/{photo['id']}")
    assert [link["target"]["kind"] for link in left["links"]] == ["person"]
    await alice.ok("DELETE", f"/api/people/{people['mykola']['id']}")
    left = await alice.ok("GET", f"/api/media/{photo['id']}")
    assert left["links"] == []
    assert _stored(file_store, photo["id"]) == [".orig", ".preview", ".thumb"]
    unlinked = await alice.ok("GET", "/api/media", unlinked="true")
    assert [m["id"] for m in unlinked["items"]] == [photo["id"]]


# -- portraits -------------------------------------------------------------------


async def test_a_portrait_is_a_square_of_a_linked_photo(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    people = await _family(alice)
    mykola, hanna = people["mykola"]["id"], people["hanna"]["id"]
    # 400 x 300: red left, blue right. Mykola on the left, Hanna on the right.
    photo = await _photo(alice, two_halves(), "wedding.png", person_id=mykola)
    await alice.ok("POST", f"/api/media/{photo['id']}/links", {"person_id": hanna})
    path = f"/api/people/{mykola}/portrait"
    square = {"x": 0.05, "y": 0.1, "w": 0.3, "h": 0.4}  # 120 x 120 px

    portrait = await alice.ok("PUT", path, {"media_id": photo["id"], "crop": square})
    assert portrait["crop"] == square
    _, headers, body = await download(alice, portrait["portrait_url"])
    assert headers["content-type"] == "image/webp"
    image = decoded(body).convert("RGB")
    assert image.size == (256, 256)
    assert _close(image.getpixel((128, 128)), (255, 0, 0))

    # The portrait url travels with every summary of the person.
    page = await alice.ok("GET", f"/api/people/{mykola}")
    assert page["portrait_url"] == portrait["portrait_url"]
    assert page["portrait"] == portrait
    listed = await alice.ok("GET", "/api/people")
    urls = {item["id"]: item["portrait_url"] for item in listed["items"]}
    assert urls == {mykola: portrait["portrait_url"], hanna: None}
    tree = await alice.ok("GET", "/api/tree", person_id=mykola)
    assert {p["id"]: p["portrait_url"] for p in tree["people"]}[mykola] == portrait["portrait_url"]
    family = await alice.ok("GET", f"/api/families/{people['family']['id']}")
    assert family["partner1"]["portrait_url"] == portrait["portrait_url"]
    media = await alice.ok("GET", f"/api/media/{photo['id']}")
    assert media["portraits"] == [mykola]

    # Another crop is another portrait: a new url, the old square gone.
    hanna_side = {"x": 0.6, "y": 0.2, "w": 0.3, "h": 0.4}
    again = await alice.ok("PUT", path, {"media_id": photo["id"], "crop": hanna_side})
    assert again["portrait_url"] != portrait["portrait_url"]
    old_id = portrait["portrait_url"].rsplit("/", 1)[1]
    assert _stored(file_store, old_id) == []
    status, _, _ = await download(alice, portrait["portrait_url"])
    assert status == 404
    _, _, body = await download(alice, again["portrait_url"])
    assert _close(decoded(body).convert("RGB").getpixel((128, 128)), (0, 0, 255))

    # Back to the placeholder: the photo and its link stay.
    await alice.ok("DELETE", path)
    assert (await alice.ok("GET", f"/api/people/{mykola}"))["portrait_url"] is None
    assert _stored(file_store, again["portrait_url"].rsplit("/", 1)[1]) == []
    status, code, _ = await alice.refused("DELETE", path)
    assert (status, code) == (404, "portrait.not_found")


async def test_event_participants_carry_their_portraits(api_database, file_store) -> None:
    """The event form shows each participant's portrait, not the placeholder."""
    alice = await member(api_database, "alice")
    people = await _family(alice)
    mykola, hanna = people["mykola"]["id"], people["hanna"]["id"]
    photo = await _photo(alice, two_halves(), "wedding.png", person_id=mykola)
    square = {"x": 0.05, "y": 0.1, "w": 0.3, "h": 0.4}
    portrait = await alice.ok(
        "PUT", f"/api/people/{mykola}/portrait", {"media_id": photo["id"], "crop": square}
    )
    birth = await alice.ok(
        "POST",
        "/api/events",
        {
            "type": "birth",
            "date": {"text": "1920"},
            "participants": [{"person_id": mykola}, {"person_id": hanna, "role": "witness"}],
        },
    )

    urls = {p["person_id"]: p["portrait_url"] for p in birth["participants"]}
    assert urls == {mykola: portrait["portrait_url"], hanna: None}
    page = await alice.ok("GET", f"/api/people/{mykola}")
    on_page = next(item for item in page["events"] if item["id"] == birth["id"])
    assert {p["person_id"]: p["portrait_url"] for p in on_page["participants"]} == urls
    event = await alice.ok("GET", f"/api/events/{birth['id']}")
    assert {p["person_id"]: p["portrait_url"] for p in event["participants"]} == urls
    # A family takes part as its partners; it has no portrait of its own.
    wedding = await alice.ok("GET", f"/api/events/{people['wedding']['id']}")
    assert [p["portrait_url"] for p in wedding["participants"]] == [None]


async def test_portrait_crop_rules(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    people = await _family(alice)
    mykola = people["mykola"]["id"]
    photo = await _photo(alice, two_halves(), "wedding.png", person_id=mykola)
    path = f"/api/people/{mykola}/portrait"

    async def refused(media_id, crop):
        return await alice.refused("PUT", path, {"media_id": media_id, "crop": crop})

    # 0.5 x 0.5 of 400 x 300 is 200 x 150: not a square.
    assert (await refused(photo["id"], {"x": 0, "y": 0, "w": 0.5, "h": 0.5}))[:2] == (
        422,
        "portrait.not_square",
    )
    assert (await refused(photo["id"], {"x": 0.8, "y": 0, "w": 0.3, "h": 0.4}))[0] == 422
    assert (await refused(photo["id"], {"x": 0, "y": 0, "w": 0, "h": 0}))[0] == 422
    assert (await refused(photo["id"], {"x": -0.1, "y": 0, "w": 0.3, "h": 0.4}))[0] == 422
    unlinked = await _photo(alice, two_halves(), "other.png")
    assert (await refused(unlinked["id"], {"x": 0, "y": 0, "w": 0.3, "h": 0.4}))[:2] == (
        422,
        "portrait.not_linked",
    )
    pdf = await _photo(alice, PDF, "a.pdf", kind="scan", person_id=mykola)
    assert (await refused(pdf["id"], {"x": 0, "y": 0, "w": 1, "h": 1}))[:2] == (
        422,
        "portrait.not_an_image",
    )
    assert (await alice.ok("GET", f"/api/people/{mykola}"))["portrait_url"] is None
    assert len(_all_files(file_store)) == 3 + 3 + 1  # no portrait square was stored


async def test_deleting_media_drops_its_links_files_and_portraits(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    people = await _family(alice)
    mykola, hanna = people["mykola"]["id"], people["hanna"]["id"]
    photo = await _photo(alice, two_halves(), "wedding.png", person_id=mykola)
    await alice.ok("POST", f"/api/media/{photo['id']}/links", {"person_id": hanna})
    await alice.ok("POST", f"/api/media/{photo['id']}/links", {"event_id": people["wedding"]["id"]})
    crop = {"x": 0, "y": 0, "w": 0.3, "h": 0.4}
    portrait = await alice.ok(
        "PUT", f"/api/people/{mykola}/portrait", {"media_id": photo["id"], "crop": crop}
    )
    other = await _photo(alice, image_bytes(), "keep.png", person_id=hanna)

    deleted = await alice.ok("DELETE", f"/api/media/{photo['id']}")
    assert deleted == {"ok": True, "links": 3, "portraits": 1}
    assert _stored(file_store, photo["id"]) == []
    assert _stored(file_store, portrait["portrait_url"].rsplit("/", 1)[1]) == []
    assert (await alice.ok("GET", f"/api/people/{mykola}"))["portrait_url"] is None
    hanna_page = await alice.ok("GET", f"/api/people/{hanna}")
    assert [(m["id"], m["position"]) for m in hanna_page["media"]] == [(other["id"], 0)]
    status, code, _ = await alice.refused("GET", f"/api/media/{photo['id']}")
    assert (status, code) == (404, "media.not_found")


async def test_unlinking_or_deleting_the_person_drops_the_portrait(
    api_database, file_store
) -> None:
    alice = await member(api_database, "alice")
    people = await _family(alice)
    mykola, hanna = people["mykola"]["id"], people["hanna"]["id"]
    photo = await _photo(alice, two_halves(), "wedding.png", person_id=mykola)
    media = await alice.ok("POST", f"/api/media/{photo['id']}/links", {"person_id": hanna})
    crop = {"x": 0, "y": 0, "w": 0.3, "h": 0.4}
    first = await alice.ok(
        "PUT", f"/api/people/{mykola}/portrait", {"media_id": photo["id"], "crop": crop}
    )
    second = await alice.ok(
        "PUT", f"/api/people/{hanna}/portrait", {"media_id": photo["id"], "crop": crop}
    )

    mykola_link = next(l for l in media["links"] if l["target"]["id"] == mykola)
    await alice.ok("DELETE", f"/api/media/{photo['id']}/links/{mykola_link['id']}")
    assert (await alice.ok("GET", f"/api/people/{mykola}"))["portrait_url"] is None
    assert _stored(file_store, first["portrait_url"].rsplit("/", 1)[1]) == []

    await alice.ok("DELETE", f"/api/people/{hanna}")
    assert _stored(file_store, second["portrait_url"].rsplit("/", 1)[1]) == []
    assert _stored(file_store, photo["id"]) == [".orig", ".preview", ".thumb"]


# -- the gallery -----------------------------------------------------------------


async def test_gallery_filters_sorts_and_cursor(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    people = await _family(alice)
    mykola = people["mykola"]["id"]
    lubny = await alice.ok("POST", "/api/places", {"names": [{"name": "Lubny"}]})

    async def add(title, kind="photo", date=None, **link):
        data = PDF if kind == "scan" else image_bytes()
        item = await _photo(alice, data, f"{title}.png", kind=kind, title=title, **link)
        if date:
            await alice.ok("PATCH", f"/api/media/{item['id']}", {"date": {"text": date}})
        return item["id"]

    wedding = await add("Wedding, Lubny, 1947", date="1947", person_id=mykola)
    await alice.ok("PATCH", f"/api/media/{wedding}", {"place_id": lubny["id"]})
    await add("Mykola in uniform, 1945", date="1945", person_id=mykola)
    await add("Hanna with Petro and Olha", date="ABT 1953", person_id=people["hanna"]["id"])
    await add(
        "Metric book page, 1921 (scan)", kind="scan", date="1921", source_id=people["s1"]["id"]
    )
    await add("Unsorted")

    async def titles(**query) -> list[str]:
        return [item["title"] for item in (await alice.ok("GET", "/api/media", **query))["items"]]

    assert await titles() == [
        "Metric book page, 1921 (scan)",
        "Mykola in uniform, 1945",
        "Wedding, Lubny, 1947",
        "Hanna with Petro and Olha",
        "Unsorted",
    ]
    assert (await titles(sort="recent"))[0] == "Unsorted"
    assert await titles(kind="scan") == ["Metric book page, 1921 (scan)"]
    assert await titles(person_id=mykola) == ["Mykola in uniform, 1945", "Wedding, Lubny, 1947"]
    assert await titles(source_id=people["s1"]["id"]) == ["Metric book page, 1921 (scan)"]
    assert await titles(place_id=lubny["id"]) == ["Wedding, Lubny, 1947"]
    # A decade: what sorts in 1940-1949; abt. 1953 and undated stay out.
    assert await titles(year_from=1940, year_to=1949) == [
        "Mykola in uniform, 1945",
        "Wedding, Lubny, 1947",
    ]
    assert await titles(year_from=1950, year_to=1959) == ["Hanna with Petro and Olha"]
    assert await titles(unlinked="true") == ["Unsorted"]
    # Words of the title in any script (KMU 2010): "Лубни" finds "Lubny".
    assert await titles(q="Лубни") == ["Wedding, Lubny, 1947"]
    assert await titles(q="metric scan") == ["Metric book page, 1921 (scan)"]

    # Pages of two cover everything once, in order.
    seen, cursor = [], None
    while True:
        page = await alice.ok("GET", "/api/media", limit=2, cursor=cursor)
        assert page["total"] == 5
        seen += [item["title"] for item in page["items"]]
        if not page["has_more"]:
            break
        cursor = page["next_cursor"]
    assert seen == await titles()
    # A cursor belongs to its filters.
    status, _, _ = await alice.refused("GET", "/api/media", kind="photo", limit=2, cursor=cursor)
    assert status == 400


async def test_a_place_gallery_and_uploads_made_there(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")

    async def place(name: str, *parents: dict, type="settlement") -> dict:
        return await alice.ok(
            "POST",
            "/api/places",
            {
                "type": type,
                "names": [{"name": name}],
                "parents": [{"parent_id": p["id"]} for p in parents],
            },
        )

    raion = await place("Verbivka raion", type="district")
    village = await place("Verbivka", raion)
    house = await place("Sadova 12", village, type="building")
    elsewhere = await place("Lypivka")

    # Uploaded from a place's page: every file is made there as it is stored.
    status, body = await upload_many(
        alice,
        [(image_bytes("red"), "front.png"), (image_bytes("blue"), "yard.png")],
        place_id=house["id"],
    )
    assert status == 201, body
    assert [item["place"]["id"] for item in body["items"]] == [house["id"], house["id"]]
    shown = await alice.ok("GET", f"/api/media/{body['items'][0]['id']}")
    assert shown["place"]["id"] == house["id"]
    await _photo(alice, image_bytes(), "square.png", title="The square", place_id=village["id"])
    await _photo(alice, image_bytes(), "pond.png", title="The pond", place_id=elsewhere["id"])
    await _photo(alice, image_bytes(), "unplaced.png", title="Unplaced")

    async def titles(**query) -> list[str]:
        return sorted(
            item["title"] for item in (await alice.ok("GET", "/api/media", **query))["items"]
        )

    # Its own photos only, as the gallery's place filter always showed them.
    assert await titles(place_id=village["id"]) == ["The square"]
    # With place_inside, a village also shows its houses' photos, and a raion both.
    assert await titles(place_id=village["id"], place_inside="true") == [
        "The square",
        "front",
        "yard",
    ]
    assert await titles(place_id=raion["id"], place_inside="true") == [
        "The square",
        "front",
        "yard",
    ]
    assert await titles(place_id=house["id"], place_inside="true") == ["front", "yard"]
    assert await titles(place_id=raion["id"]) == []

    # A place that is not this archive's: refused, and nothing is stored.
    before = (await alice.ok("GET", "/api/media"))["total"]
    status, body = await upload(bob, image_bytes(), "bob.png", place_id=village["id"])
    assert (status, body["detail"]["code"]) == (404, "place.not_found")
    status, body = await upload(alice, image_bytes(), "x.png", place_id="not-a-uuid")
    assert status == 422
    assert (await alice.ok("GET", "/api/media"))["total"] == before
    assert (await bob.ok("GET", "/api/media"))["total"] == 0


async def test_editing_a_media_item(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    lubny = await alice.ok("POST", "/api/places", {"names": [{"name": "Lubny"}]})
    photo = await _photo(alice, image_bytes(), "IMG_2231.png")
    edited = await alice.ok(
        "PATCH",
        f"/api/media/{photo['id']}",
        {
            "title": "Wedding, Lubny, 1947",
            "kind": "scan",
            "description": "Mykola and Hanna outside the registry office",
            "date": {"text": "12 OCT 1947"},
            "place_id": lubny["id"],
        },
    )
    assert edited["title"] == "Wedding, Lubny, 1947"
    assert edited["kind"] == "scan"
    assert edited["date"]["display"] == "12 Oct 1947"
    assert edited["place"]["name"] == "Lubny"
    assert edited["uploaded_by"] is not None
    cleared = await alice.ok("PATCH", f"/api/media/{photo['id']}", {"date": None, "place_id": None})
    assert (cleared["date"], cleared["place"]) == (None, None)
    status, _, _ = await alice.refused("PATCH", f"/api/media/{photo['id']}", {"title": None})
    assert status == 422
    text = await _photo(alice, TEXT, "notes.txt", kind="document")
    status, code, _ = await alice.refused("PATCH", f"/api/media/{text['id']}", {"kind": "photo"})
    assert (status, code) == (422, "media.kind_mismatch")

    # A place with media is in use; a merge moves them.
    await alice.ok("PATCH", f"/api/media/{photo['id']}", {"place_id": lubny["id"]})
    status, code, params = await alice.refused("DELETE", f"/api/places/{lubny['id']}")
    assert (status, code, params["media"]) == (409, "place.in_use", "1")
    lubni = await alice.ok("POST", "/api/places", {"names": [{"name": "Лубни"}]})
    merged = await alice.ok("POST", f"/api/places/{lubny['id']}/merge", {"into": lubni["id"]})
    assert merged["moved_media"] == 1
    assert (await alice.ok("GET", f"/api/media/{photo['id']}"))["place"]["id"] == lubni["id"]


# -- workspaces ------------------------------------------------------------------


async def test_another_workspaces_media_is_not_found(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    bob = await member(api_database, "bob")
    people = await _family(alice)
    mykola = people["mykola"]["id"]
    photo = await _photo(alice, two_halves(), "wedding.png", person_id=mykola)
    portrait = await alice.ok(
        "PUT",
        f"/api/people/{mykola}/portrait",
        {"media_id": photo["id"], "crop": {"x": 0, "y": 0, "w": 0.3, "h": 0.4}},
    )
    bob_person = await bob.person(name("Bob"))
    bob_photo = await _photo(bob, image_bytes(), "bob.png", person_id=bob_person["id"])

    for url in (photo["file_url"], photo["thumbnail_url"], photo["preview_url"]):
        status, _, body = await download(bob, url)
        assert status == 404
        assert body[:4] != b"\x89PNG"
    status, _, _ = await download(bob, portrait["portrait_url"])
    assert status == 404
    media_path = f"/api/media/{photo['id']}"
    for method, payload in (("GET", None), ("PATCH", {"title": "x"}), ("DELETE", None)):
        status, code, _ = await bob.refused(method, media_path, payload)
        assert (status, code) == (404, "media.not_found")
    status, code, _ = await bob.refused(
        "POST", f"{media_path}/links", {"person_id": bob_person["id"]}
    )
    assert (status, code) == (404, "media.not_found")
    link = photo["links"][0]["id"]
    status, _, _ = await bob.refused("DELETE", f"{media_path}/links/{link}")
    assert status == 404
    # Bob's media cannot be linked to Alice's people, nor become their portrait.
    for target in ("person_id", "event_id", "source_id", "family_id"):
        target_id = {
            "person_id": mykola,
            "event_id": people["wedding"]["id"],
            "source_id": people["s1"]["id"],
            "family_id": people["family"]["id"],
        }[target]
        status, code, params = await bob.refused(
            "POST", f"/api/media/{bob_photo['id']}/links", {target: target_id}
        )
        assert (status, params.get("path")) == (404, target), code
        status, body = await upload(bob, image_bytes(), "x.png", **{target: target_id})
        assert status == 404, body
    status, code, _ = await alice.refused(
        "PUT",
        f"/api/people/{mykola}/portrait",
        {"media_id": bob_photo["id"], "crop": {"x": 0, "y": 0, "w": 1, "h": 1}},
    )
    assert (status, code) == (404, "media.not_found")
    status, code, _ = await bob.refused(
        "PUT",
        f"/api/people/{mykola}/portrait",
        {"media_id": bob_photo["id"], "crop": {"x": 0, "y": 0, "w": 1, "h": 1}},
    )
    assert (status, code) == (404, "person.not_found")
    # A link under another media's id is not found either.
    status, code, _ = await alice.refused(
        "DELETE", f"/api/media/{photo['id']}/links/{bob_photo['links'][0]['id']}"
    )
    assert (status, code) == (404, "media_link.not_found")
    assert [m["id"] for m in (await bob.ok("GET", "/api/media"))["items"]] == [bob_photo["id"]]
    assert (await bob.ok("GET", "/api/media", person_id=mykola))["items"] == []
    assert (await alice.ok("GET", f"/api/media/{photo['id']}"))["portraits"] == [mykola]


async def test_a_small_face_in_a_big_camera_jpeg_still_makes_a_portrait(
    api_database, file_store, monkeypatch
) -> None:
    """A crop of 300 px would decode the whole photo at full size; over the
    budget it is decoded at half size instead of being refused."""

    alice = await member(api_database, "alice")
    person = await alice.person(name("Mykola"))
    monkeypatch.setitem(decode.MAX_DECODED_PIXELS, "JPEG", 4_000_000)
    # 4000 x 3200 (12.8 MP) baseline: the upload decodes at half size and passes.
    photo = await _photo(alice, two_halves((4000, 3200), "JPEG"), "big.jpg", person_id=person["id"])
    crop = {"x": 0.1, "y": 0.1, "w": 0.075, "h": 0.09375}  # 300 x 300 px on the red half
    portrait = await alice.ok(
        "PUT", f"/api/people/{person['id']}/portrait", {"media_id": photo["id"], "crop": crop}
    )
    _, _, body = await download(alice, portrait["portrait_url"])
    square = decoded(body).convert("RGB")
    assert square.size == (256, 256)
    assert _close(square.getpixel((128, 128)), (255, 0, 0))


async def test_a_crop_of_a_few_pixels_is_refused_as_too_small(api_database, file_store) -> None:
    alice = await member(api_database, "alice")
    person = await alice.person(name("Mykola"))
    photo = await _photo(alice, two_halves((2400, 1600)), "w.png", person_id=person["id"])
    status, code, params = await alice.refused(
        "PUT",
        f"/api/people/{person['id']}/portrait",
        {"media_id": photo["id"], "crop": {"x": 0.5, "y": 0.5, "w": 0.0002, "h": 0.0003}},
    )
    assert (status, code, params["min_side"]) == (422, "portrait.too_small", "16")


async def test_the_media_limit_is_checked_again_under_the_lock(
    api_database, file_store, file_limits, monkeypatch
) -> None:
    """An upload admitted while there was room (another upload filled it
    meanwhile) is refused when it commits, and leaves no file."""

    from app.application.media import commands

    alice = await member(api_database, "alice")
    file_limits["media_max"] = 1
    await _photo(alice)

    async def admitted_meanwhile(*_args, **_kwargs):
        return None  # the room this upload saw before the other one committed

    monkeypatch.setattr(commands, "admit_upload", admitted_meanwhile)
    status, body = await upload(alice, image_bytes("blue"), "late.png")
    assert status == 409, body
    assert body["detail"]["code"] == "media.limit_reached"
    assert len(_all_files(file_store)) == 3  # the first photo's three variants only


async def test_a_portrait_unlinked_while_its_square_renders_is_refused(
    api_database, file_store, monkeypatch
) -> None:
    from app.application.media import commands

    alice = await member(api_database, "alice")
    person = await alice.person(name("Mykola"))
    photo = await _photo(alice, two_halves(), "w.png", person_id=person["id"])
    link = photo["links"][0]["id"]
    real_close = commands.close_clean_read_transaction

    async def unlinked_meanwhile(db):
        await real_close(db)
        await alice.ok("DELETE", f"/api/media/{photo['id']}/links/{link}")

    monkeypatch.setattr(commands, "close_clean_read_transaction", unlinked_meanwhile)
    status, code, _ = await alice.refused(
        "PUT",
        f"/api/people/{person['id']}/portrait",
        {"media_id": photo["id"], "crop": {"x": 0, "y": 0, "w": 0.3, "h": 0.4}},
    )
    assert (status, code) == (422, "portrait.not_linked")
    assert [path.suffix for path in _all_files(file_store)] == [".orig", ".preview", ".thumb"]
    assert (await alice.ok("GET", f"/api/people/{person['id']}"))["portrait_url"] is None


async def test_an_upload_racing_a_person_delete_leaves_no_file(
    api_database_url, api_database, file_store, monkeypatch
) -> None:
    """The upload commits under the archive lock a person delete holds: an
    upload linked to the person that started before the delete committed
    answers 404 and removes what it wrote. PostgreSQL only (SQLite renders no
    row lock)."""

    import asyncio

    from app.application.people import commands as people_commands

    if not api_database_url.startswith("postgresql"):
        pytest.skip("the archive lock is a PostgreSQL row lock")
    alice = await member(api_database, "alice")
    olha = await alice.person(name("Olha"))
    reading = asyncio.Event()
    real_portrait_ids = people_commands.media_reads.portrait_ids

    async def slow_portrait_ids(*args, **kwargs):
        found = await real_portrait_ids(*args, **kwargs)
        reading.set()
        await asyncio.sleep(0.5)  # the delete holds the lock a while longer
        return found

    monkeypatch.setattr(people_commands.media_reads, "portrait_ids", slow_portrait_ids)

    async def upload_once_the_delete_holds_the_lock():
        await reading.wait()
        return await upload(alice, image_bytes(), "late.png", person_id=olha["id"])

    deleted, (status, body) = await asyncio.gather(
        alice.ok("DELETE", f"/api/people/{olha['id']}"),
        upload_once_the_delete_holds_the_lock(),
    )
    assert deleted == {"ok": True}
    assert status == 404, body
    assert _all_files(file_store) == []
