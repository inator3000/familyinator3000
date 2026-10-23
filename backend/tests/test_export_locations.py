"""Photo locations in an export (A-P3-2): the copies a ZIP export packs lose
where each photo was taken unless the user keeps it; the archive's originals
never change. ``locations.strip`` per format, then the export as a client
gets it. Fictional coordinates only.
"""

from __future__ import annotations

import io
import struct
import zipfile

import pytest
from PIL import Image, PngImagePlugin

from app.application.exports import files, locations
from tests.app_http import app_request_raw
from tests.family_support import Member
from tests.media_support import download, upload

GPS = 0x8825
MAKE = 0x010F
XMP = (
    '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
    'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" '
    'xmlns:exif="http://ns.adobe.com/exif/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/" '
    'xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/" '
    'exif:GPSLatitude="50,27.0N" exif:GPSLongitude="30,31.0E" photoshop:City="Полтава">'
    "<dc:description>Весілля 1987</dc:description>"
    "<exif:GPSAltitude>100/1</exif:GPSAltitude></rdf:Description></rdf:RDF></x:xmpmeta>"
).encode()
TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp", "AVIF": "image/avif"}


def _exif() -> Image.Exif:
    exif = Image.Exif()
    exif[MAKE] = "Fictional Camera"
    gps = exif.get_ifd(GPS)
    gps.update({1: "N", 2: (50.0, 27.0, 0.0), 3: "E", 4: (30.0, 31.0, 0.0)})
    return exif


def located(fmt: str, xmp: bool = True) -> bytes:
    """A photo that says where it was taken: EXIF GPS and an XMP location."""

    image = Image.new("RGB", (64, 48), (200, 100, 50))
    out = io.BytesIO()
    if fmt == "PNG":
        info = PngImagePlugin.PngInfo()
        if xmp:
            info.add_itxt("XML:com.adobe.xmp", XMP.decode(), zip=True)
        image.save(out, fmt, exif=_exif(), pnginfo=info)
    else:
        image.save(out, fmt, exif=_exif(), **({"xmp": XMP} if xmp else {}))
    return out.getvalue()


def _xmp_of(image: Image.Image) -> bytes:
    found = image.info.get("xmp") or image.info.get("XML:com.adobe.xmp") or b""
    return found.encode() if isinstance(found, str) else found


@pytest.mark.parametrize("fmt", list(TYPES))
def test_a_photo_loses_its_location_and_keeps_the_rest(fmt):
    original = located(fmt)
    assert locations.names_place(original, TYPES[fmt])

    stripped = locations.strip(original, TYPES[fmt])

    assert stripped is not None
    assert not locations.names_place(stripped, TYPES[fmt])
    with Image.open(io.BytesIO(stripped)) as image, Image.open(io.BytesIO(original)) as before:
        exif = image.getexif()
        assert dict(exif.get_ifd(GPS)) == {}
        assert exif[MAKE] == "Fictional Camera"
        xmp = _xmp_of(image)
        assert "Весілля 1987".encode() in xmp
        assert b"GPS" not in xmp and b"photoshop:City" not in xmp
        assert image.tobytes() == before.tobytes()  # the same pixels
    if fmt != "PNG":  # changed in place; a PNG's compressed XMP chunk is written again
        assert len(stripped) == len(original)


def test_a_photo_without_a_location_comes_back_as_it_is():
    exif = Image.Exif()
    exif[MAKE] = "Cam"
    out = io.BytesIO()
    Image.new("RGB", (32, 32), "teal").save(out, "JPEG", exif=exif)
    assert locations.strip(out.getvalue(), "image/jpeg") == out.getvalue()


def test_a_second_picture_in_the_file_loses_its_location_too():
    """Cameras append a preview picture (MPO) with its own EXIF."""

    first = io.BytesIO()
    Image.new("RGB", (32, 32), "navy").save(first, "JPEG")
    data = first.getvalue() + located("JPEG", xmp=False)
    stripped = locations.strip(data, "image/jpeg")
    assert stripped is not None
    tail = stripped[len(first.getvalue()) :]
    with Image.open(io.BytesIO(tail)) as second:
        assert dict(second.getexif().get_ifd(GPS)) == {}
        assert second.getexif()[MAKE] == "Fictional Camera"


def unreadable_location() -> bytes:
    """A JPEG whose GPS pointer leads outside its EXIF: Pillow still opens it."""

    data = bytearray(located("JPEG", xmp=False))
    start = data.find(b"Exif\x00\x00") + 6
    order = "<" if data[start : start + 2] == b"II" else ">"
    ifd = start + struct.unpack_from(order + "I", data, start + 4)[0]
    for index in range(struct.unpack_from(order + "H", data, ifd)[0]):
        entry = ifd + 2 + 12 * index
        if struct.unpack_from(order + "H", data, entry)[0] == GPS:
            struct.pack_into(order + "I", data, entry + 8, 0xFFFFFF)
    return bytes(data)


def test_hostile_xmp_is_refused_at_once_not_after_minutes():
    """Rei r1 on #83: a location tag that never ends, or long runs of name
    characters, must not make the scan quadratic (it holds the GIL)."""

    import time

    for xmp in (
        b"<x:xmpmeta>" + b"<a:GPS>" * 60_000,
        b'<rdf:Description a:GPS="' * 20_000,
        b"<x:xmpmeta " + b"a" * 400_000 + b":GPSLatitude='1'/>",
        b"<x:xmpmeta " + b"a" * 400_000 + b"/>",  # a run naming nothing (r2)
    ):
        out = io.BytesIO()
        Image.new("RGB", (16, 16), "teal").save(out, "WEBP", xmp=xmp)
        started = time.perf_counter()
        locations.strip(out.getvalue(), "image/webp")
        assert time.perf_counter() - started < 2  # quadratic took 90 s at 512 KiB
    huge = io.BytesIO()
    Image.new("RGB", (16, 16), "teal").save(
        huge, "WEBP", xmp=b"<a:GPS>1</a:GPS>" + b" " * (locations.MAX_XMP + 1)
    )
    assert locations.strip(huge.getvalue(), "image/webp") is None


def test_bytes_after_a_picture_stay_unless_they_may_hide_a_location():
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "teal").save(out, "PNG")
    data = out.getvalue() + b"trailer"
    assert locations.strip(data, "image/png") == data

    # A second PNG with an eXIf GPS block (raw TIFF, no "Exif" name) after the first
    # picture: Rei r2 on #83. Left as it is and named, never packed as "removed".
    second = io.BytesIO()
    Image.new("RGB", (8, 8), "teal").save(second, "PNG", exif=_exif())
    assert b"eXIf" in second.getvalue()
    assert locations.strip(out.getvalue() + second.getvalue(), "image/png") is None
    assert locations.strip(located("JPEG", xmp=False) + second.getvalue(), "image/jpeg") is None


def test_a_camera_mpo_or_hdr_jpeg_is_stripped_through_its_mp_index():
    """Rei r3 on #83: the MPF index (APP2) is a TIFF structure of offsets, not hidden
    metadata; cameras (preview frame) and phones (HDR gain map) write it."""

    out = io.BytesIO()
    Image.new("RGB", (64, 48), "navy").save(
        out, "MPO", save_all=True, append_images=[Image.new("RGB", (32, 24), "gold")], exif=_exif()
    )
    data = out.getvalue()
    assert locations.names_place(data, "image/jpeg")
    stripped = locations.strip(data, "image/jpeg")
    assert stripped is not None and len(stripped) == len(data)
    with Image.open(io.BytesIO(stripped)) as image:
        assert getattr(image, "n_frames", 1) == 2
        for frame in range(2):
            image.seek(frame)
            image.load()
            assert dict(image.getexif().get_ifd(GPS)) == {}


@pytest.mark.parametrize("fmt", ["JPEG", "WEBP", "AVIF"])
def test_a_second_located_file_after_the_picture_is_never_reported_removed(fmt):
    """Rei r3 on #83: whatever follows the picture is kept as it is, so a second file
    with its own GPS (or a bare TIFF) there makes the file Unsafe."""

    # (A JPEG after a JPEG is a second picture and is stripped: see above.)
    tails = [_exif().tobytes()] + ([] if fmt == "JPEG" else [located(fmt, xmp=False)])
    for tail in tails:
        assert locations.strip(located(fmt, xmp=False) + tail, TYPES[fmt]) is None


def _segment(marker: int, payload: bytes) -> bytes:
    return bytes((0xFF, marker)) + struct.pack(">H", len(payload) + 2) + payload


def _box(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body) + 8) + kind + body


IIM = (
    b"\x1c\x02\x5a" + struct.pack(">H", len("Полтава".encode())) + "Полтава".encode()
    + b"\x1c\x02\x78" + struct.pack(">H", len("Весілля".encode())) + "Весілля".encode()
)  # fmt: skip
RESOURCES = b"8BIM\x04\x04\x00\x00" + struct.pack(">I", len(IIM)) + IIM


def test_the_legacy_iptc_city_goes_too():
    """Rei r5 on #83: Lightroom and Photoshop write the IPTC place twice, in XMP and
    in IPTC-IIM (JPEG APP13, ImageMagick's PNG raw profile)."""

    plain = io.BytesIO()
    Image.new("RGB", (32, 24), "teal").save(plain, "JPEG")
    data = plain.getvalue()
    jpeg = data[:2] + _segment(0xED, b"Photoshop 3.0\x00" + RESOURCES) + data[2:]
    assert locations.names_place(jpeg, "image/jpeg")
    stripped = locations.strip(jpeg, "image/jpeg")
    assert stripped is not None and len(stripped) == len(jpeg)
    assert "Полтава".encode() not in stripped and "Весілля".encode() in stripped

    info = PngImagePlugin.PngInfo()
    hexed = RESOURCES.hex()
    info.add_text("Raw profile type iptc", f"\niptc\n{len(RESOURCES):8d}\n{hexed}\n")
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "teal").save(out, "PNG", pnginfo=info)
    assert locations.names_place(out.getvalue(), "image/png")
    stripped = locations.strip(out.getvalue(), "image/png")
    assert stripped is not None
    with Image.open(io.BytesIO(stripped)) as image:
        profile = bytes.fromhex("".join(image.info["Raw profile type iptc"].split()[2:]))
    assert "Полтава".encode() not in profile and "Весілля".encode() in profile


def test_a_motion_photo_keeps_its_video_without_a_place():
    """Rei r5 on #83: a phone's motion photo is a JPEG with an MP4 after it; the
    MP4's place (©xyz) goes, the video stays."""

    xyz = _box(b"\xa9xyz", struct.pack(">HH", 14, 0) + b"+50.45+030.52/")
    mp4 = (
        _box(b"ftyp", b"mp42\x00\x00\x00\x00mp42isom")
        + _box(b"moov", _box(b"udta", xyz))
        + _box(b"mdat", b"\x00" * 64)
    )
    for tail, place in ((mp4, True), (mp4.replace(b"\xa9xyz", b"name"), False)):
        data = located("JPEG", xmp=False) + tail
        assert locations.names_place(data, "image/jpeg")
        stripped = locations.strip(data, "image/jpeg")
        assert stripped is not None and len(stripped) == len(data)
        assert b"+50.45" not in stripped if place else stripped.endswith(tail)
        with Image.open(io.BytesIO(stripped)) as image:
            assert dict(image.getexif().get_ifd(GPS)) == {}


def test_an_avif_xmp_box_loses_its_place():
    """Rei r5 on #83: XMP may sit in a top-level ``uuid`` box; any other unknown
    top-level box makes the file Unsafe."""

    xmp_uuid = bytes.fromhex("be7acfcb97a942e89c71999491e3afac")
    data = located("AVIF", xmp=False) + _box(b"uuid", xmp_uuid + XMP)
    stripped = locations.strip(data, "image/avif")
    assert stripped is not None and b"GPSLatitude" not in stripped
    assert "Весілля 1987".encode() in stripped
    assert locations.strip(located("AVIF", xmp=False) + _box(b"wxyz", XMP), "image/avif") is None


def _mp4(*udta: bytes, after: bytes = b"") -> bytes:
    return (
        _box(b"ftyp", b"mp42\x00\x00\x00\x00mp42isom")
        + _box(b"moov", _box(b"udta", b"".join(udta)))
        + _box(b"mdat", b"\x00" * 64)
        + after
    )


def test_every_iso_place_goes_or_the_file_is_named():
    """Rei r6 on #83: one rule for an AVIF's and a motion photo's top-level boxes."""

    xyz = _box(b"\xa9xyz", struct.pack(">HH", 14, 0) + b"+50.45+030.52/")
    loci = _box(b"loci", b"\x00" * 6 + b"Poltava\x00" + b"\x00" * 12)
    in_ilst = _box(b"meta", b"\x00" * 4 + _box(b"hdlr", b"\x00" * 24) + _box(b"ilst", xyz))
    exif_in_free = _box(b"free", _exif().tobytes())
    jpeg = located("JPEG", xmp=False)
    bare_tiff = _exif().tobytes()[6:]
    padded_tiff = bare_tiff + b"\x00" * (-len(bare_tiff) % 4)  # Rei r10: brands by length
    # Rei r9: an ASCII packet passes as brands.
    printable_xmp = b'<x:xmpmeta><rdf:Description exif:GPSLatitude="50,27.0N"/></x:xmpmeta>'
    printable_xmp = printable_xmp.ljust(len(printable_xmp) + (-len(printable_xmp)) % 4, b" ")
    # Taken out where it is known; left where it is not, and then the file is named.
    for tail, stripped in (
        (_mp4(loci), True),
        (_mp4(in_ilst), False),
        (_mp4(xyz, after=exif_in_free), False),
        (_mp4(xyz, after=_box(b"wxyz", b"")), False),
        (_mp4(xyz, after=_box(b"free", xyz)), False),
        (_mp4(xyz, after=_box(b"free", _exif().tobytes()[6:])), False),
        (_mp4(_box(b"XMP_", XMP)), False),
        (_mp4(xyz, after=_mp4(xyz)), False),
        (_mp4(_box(b"XMP_", _exif().tobytes()[6:])), False),  # binary metadata in moov
        (
            _box(b"ftyp", b"mp42\x00\x00\x00\x00mp42isom" + _exif().tobytes()[6:]) + _mp4()[24:],
            False,
        ),
        (_box(b"ftyp", b"mp42\x00\x00\x00\x00mp42isom" + xyz) + _mp4()[24:], False),
        (_box(b"ftyp", b"mp42\x00\x00\x00\x00mp42isom" + printable_xmp) + _mp4()[24:], False),
        (
            _box(b"ftyp", b"mp42\x00\x00\x00\x00mp42isom" + b"loci+50.4500+030.5200/  ")
            + _mp4()[24:],
            False,
        ),
        (_box(b"ftyp", b"mp42\x00\x00\x00\x00mp42isom" + padded_tiff) + _mp4()[24:], False),
    ):
        out = locations.strip(jpeg + tail, "image/jpeg")
        assert (out is not None) is stripped, tail
        if out is not None:
            assert b"Poltava" not in out
    avif = located("AVIF", xmp=False)
    out = locations.strip(avif + _box(b"moov", _box(b"udta", xyz)), "image/avif")
    assert out is not None and b"+50.45" not in out
    assert locations.strip(avif + _box(b"uuid", bytes(16) + XMP), "image/avif") is None
    assert locations.strip(avif + exif_in_free, "image/avif") is None


def test_a_large_iim_block_is_read_once():
    """Rei r7 on #83: the padding check must not copy the rest of the block per
    record (quadratic); a PNG iptc profile has no 64 KiB segment bound."""

    import time

    records = b"\x1c\x02\x05\x00\x00" * 400_000  # 2 MB of empty 2:05 records
    info = PngImagePlugin.PngInfo()
    info.add_text("Raw profile type iptc", f"\niptc\n{len(records):8d}\n{records.hex()}\n")
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "teal").save(out, "PNG", pnginfo=info)
    started = time.perf_counter()
    assert locations.strip(out.getvalue(), "image/png") is not None
    assert time.perf_counter() - started < 2


def test_iim_padding_and_a_bare_png_iim_profile():
    """Rei r6 on #83: NULs after the last IIM record are padding (ExifTool and
    Pillow read past them); an ImageMagick iptc profile may be bare IIM."""

    plain = io.BytesIO()
    Image.new("RGB", (32, 24), "teal").save(plain, "JPEG")
    data = plain.getvalue()
    padded = IIM + b"\x00" * 4
    block = b"8BIM\x04\x04\x00\x00" + struct.pack(">I", len(padded)) + padded
    jpeg = data[:2] + _segment(0xED, b"Photoshop 3.0\x00" + block) + data[2:]
    stripped = locations.strip(jpeg, "image/jpeg")
    assert stripped is not None and "Полтава".encode() not in stripped

    info = PngImagePlugin.PngInfo()
    info.add_text("Raw profile type iptc", f"\niptc\n{len(IIM):8d}\n{IIM.hex()}\n")
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "teal").save(out, "PNG", pnginfo=info)
    stripped = locations.strip(out.getvalue(), "image/png")
    assert stripped is not None
    with Image.open(io.BytesIO(stripped)) as image:
        profile = bytes.fromhex("".join(image.info["Raw profile type iptc"].split()[2:]))
    assert "Полтава".encode() not in profile and "Весілля".encode() in profile


def test_metadata_hidden_where_no_reader_looks_is_never_reported_removed():
    """Rei r5 nit on #83: a bare TIFF after the picture, and an EXIF segment nested
    inside another segment, make the file Unsafe."""

    exif = _exif().tobytes()
    assert exif.startswith(b"Exif\x00\x00")
    assert locations.strip(located("JPEG", xmp=False) + exif[6:], "image/jpeg") is None
    plain = io.BytesIO()
    Image.new("RGB", (32, 24), "teal").save(plain, "JPEG")
    data = plain.getvalue()
    nested = data[:2] + _segment(0xE2, b"ICC_PROFILE\x00" + _segment(0xE1, exif)) + data[2:]
    assert locations.strip(nested, "image/jpeg") is None


def test_a_file_that_cannot_be_changed_safely_is_left_alone():
    assert locations.strip(unreadable_location(), "image/jpeg") is None
    assert locations.strip(b"\xff\xd8\xff\xe1\x00\x08Exif\x00\x00", "image/jpeg") is None


# -- the export as a client gets it ---------------------------------------------------------------


async def _export(member: Member, keep: bool | None = None) -> zipfile.ZipFile:
    query = "?version=7.0&with_media=true"
    if keep is not None:
        query += f"&keep_locations={'true' if keep else 'false'}"
    status, _headers, body = await app_request_raw(
        "GET",
        "/api/export/gedcom" + query,
        headers={"authorization": f"Bearer {member.token}"},
        client_host=member.host,
    )
    assert status == 200, body[:300]
    return zipfile.ZipFile(io.BytesIO(body))


def _member(archive: zipfile.ZipFile, name: str) -> bytes:
    return archive.read(f"media/{name}")


@pytest.mark.asyncio
async def test_the_gedzip_strips_photo_locations_unless_kept(owner, stores):
    original = located("JPEG")
    status, photo = await upload(owner, original, "IMG_0001.jpg")
    assert status == 201, photo

    archive = await _export(owner)
    packed = _member(archive, "IMG_0001.jpg")
    with Image.open(io.BytesIO(packed)) as image:
        assert dict(image.getexif().get_ifd(GPS)) == {}
    assert b"GPSLatitude" not in packed
    assert archive.comment.decode() == files.SUMMARY_REMOVED

    kept = await _export(owner, keep=True)
    assert _member(kept, "IMG_0001.jpg") == original
    assert kept.comment.decode() == files.SUMMARY_KEPT

    # The archive's own file is the upload, byte for byte, after both.
    status, _headers, body = await download(owner, photo["file_url"])
    assert (status, body) == (200, original)


@pytest.mark.asyncio
async def test_the_export_names_a_photo_it_could_not_strip(owner, stores):
    status, _ = await upload(owner, located("PNG"), "garden.png")
    assert status == 201
    broken = unreadable_location()
    status, _ = await upload(owner, broken, "odd.jpg")
    assert status == 201

    archive = await _export(owner, keep=False)

    assert _member(archive, "odd.jpg") == broken
    assert locations.strip(_member(archive, "garden.png"), "image/png") is not None
    assert not locations.names_place(_member(archive, "garden.png"), "image/png")
    assert archive.comment.decode().splitlines() == [
        (
            "Familyinator3000 export: photo locations removed, except from 1 file whose "
            "metadata could not be changed safely:"
        ),
        "media/odd.jpg",
    ]
