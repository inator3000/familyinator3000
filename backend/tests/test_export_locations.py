"""Photo locations in an export: the copies a ZIP export packs lose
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
from tests.family_support import Member, member
from tests.gedcom_support import imported, lines, zipped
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


@pytest.mark.parametrize(
    "marker", [0xFE, 0xE4, 0xEB, 0xE1], ids=["COM", "APP4", "APP11 (C2PA)", "another APP1"]
)
def test_a_location_in_a_segment_never_edited_means_the_file_cannot_be_cleaned(marker):
    """The stripper only looked into APP1 and APP13, so these came back as «clean»."""

    plain = _plain_jpeg()
    payload = b"urn:fictional-extension\x00" + XMP
    original = plain[:2] + _segment(marker, payload) + plain[2:]

    assert locations.names_place(original, "image/jpeg")
    assert locations.strip(original, "image/jpeg") is None


# A Photoshop resource holding IIM's City, in binary: no XMP name to find.
IPTC_CITY = b"8BIM\x04\x04\x00\x00\x00\x00\x00\x09\x1c\x02\x5a\x00\x04Kyiv\x00"


@pytest.mark.parametrize(
    "block",
    [
        b"Exif\x00\x00II*\x00",
        b"MM\x00*",
        b"\xff\xd8\xff\xe1\x00\x10Exif\x00\x00thumbnail",
        b"\xff\xd8\xff\xe1\x01\x00" + XMP,
        b"\xff\xd8\xff\xed\x00\x40Photoshop 3.0\x00" + IPTC_CITY,
        IPTC_CITY,
        b"Photoshop 3.0\x00MeSa",
        b"RIFF....WEBP",
        b"iTXtXML",
    ],
    ids=[
        "EXIF",
        "TIFF",
        "thumbnail with EXIF",
        "thumbnail with XMP",
        "thumbnail with IPTC",
        "bare Photoshop block",
        "Photoshop name alone",
        "WebP",
        "PNG text",
    ],
)
@pytest.mark.parametrize("marker", [0xFE, 0xEB], ids=["COM", "APP11 (C2PA)"])
def test_a_metadata_block_in_a_segment_never_edited_means_the_file_cannot_be_cleaned(marker, block):
    plain = _plain_jpeg()
    original = plain[:2] + _segment(marker, b"JP\x00\x01" + block) + plain[2:]

    assert locations.strip(original, "image/jpeg") is None


@pytest.mark.parametrize("marker", [0xFE, 0xE4, 0xEB], ids=["COM", "APP4", "APP11 (C2PA)"])
def test_a_tiff_header_behind_an_mpf_name_counts_outside_app2(marker):
    plain = _plain_jpeg()
    original = plain[:2] + _segment(marker, b"MPF\x00II*\x00tags") + plain[2:]

    assert locations.strip(original, "image/jpeg") is None


@pytest.mark.parametrize(
    ("marker", "payload"),
    [
        (0xE2, b"ICC_PROFILE\x00\x01\x01acspRGB XYZ desc"),
        (0xEE, b"Adobe\x00d\x00\x00\x00\x00\x00"),
        (0xFE, b"Created with a fictional scanner"),
        (0xEB, b"JP\x00\x01jumbc2pa.signature"),  # C2PA without a location stays as it is
        (0xEB, b"JP\x00\x01jumbc2pa.thumbnail\xff\xd8\xff\xe0JFIF plain"),  # as real ones have
        (0xE0, b"JFXX\x00\x10\xff\xd8\xff\xe0plain thumbnail"),
    ],
    ids=["ICC", "Adobe", "COM", "C2PA", "C2PA with a plain thumbnail", "JFXX thumbnail"],
)
def test_a_segment_that_names_no_place_keeps_the_file_cleanable(marker, payload):
    plain = _plain_jpeg()
    original = plain[:2] + _segment(marker, payload) + plain[2:]

    assert locations.strip(original, "image/jpeg") == original


def test_a_c2pa_photo_with_a_plain_thumbnail_still_loses_its_gps():
    c2pa = _segment(0xEB, b"JP\x00\x01jumbc2pa.thumbnail\xff\xd8\xff\xe0JFIF plain")
    photo = located("JPEG")
    original = photo[:2] + c2pa + photo[2:]

    stripped = locations.strip(original, "image/jpeg")

    assert stripped is not None
    assert c2pa in stripped
    with Image.open(io.BytesIO(stripped)) as image:
        assert dict(image.getexif().get_ifd(GPS)) == {}


@pytest.mark.parametrize(
    ("marker", "head"),
    [(0xFE, b""), (0xEB, b"JP\x00\x01\x00\x00\x00\x02\x00\x01\x00\x00jumb")],
    ids=["two comments", "two segments of a C2PA box"],
)
def test_a_location_split_across_two_segments_means_the_file_cannot_be_cleaned(marker, head):
    text = b'<rdf:Description exif:GPSLatitude="50,27.0N"/>'
    at = text.index(b":GPS") + len(b":G")
    plain = _plain_jpeg()
    segments = _segment(marker, head + text[:at]) + _segment(marker, head + text[at:])
    original = plain[:2] + segments + plain[2:]

    assert locations.strip(original, "image/jpeg") is None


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


def _plain_jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (32, 32), "teal").save(out, "JPEG")
    return out.getvalue()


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
    """A location tag that never ends, or long runs of name
    characters, must not make the scan quadratic (it holds the GIL)."""

    import time

    for xmp in (
        b"<x:xmpmeta>" + b"<a:GPS>" * 60_000,
        b'<rdf:Description a:GPS="' * 20_000,
        b"<x:xmpmeta " + b"a" * 400_000 + b":GPSLatitude='1'/>",
        b"<x:xmpmeta " + b"a" * 400_000 + b"/>",  # a run naming nothing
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
    # picture. Left as it is and named, never packed as "removed".
    second = io.BytesIO()
    Image.new("RGB", (8, 8), "teal").save(second, "PNG", exif=_exif())
    assert b"eXIf" in second.getvalue()
    assert locations.strip(out.getvalue() + second.getvalue(), "image/png") is None
    assert locations.strip(located("JPEG", xmp=False) + second.getvalue(), "image/jpeg") is None


def test_a_camera_mpo_or_hdr_jpeg_is_stripped_through_its_mp_index():
    """The MPF index (APP2) is a TIFF structure of offsets, not hidden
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
    """Whatever follows the picture is kept as it is, so a second file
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
    """Lightroom and Photoshop write the IPTC place twice, in XMP and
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
    """A phone's motion photo is a JPEG with an MP4 after it; the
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


# Samsung's SEF trailer, built here: blocks, then the directory that ends the file.
SEF_TYPES = {b"MotionPhoto_Data": 0x0A30, b"Image_UTC_Data": 0x0A01, b"MCC_Data": 0x0AA1}


def _sef(*blocks: tuple, before: bytes = b"") -> bytes:
    """``before`` (an MP4 a ``mpv2`` block points at), the blocks (name, data and the
    type, by default the name's), the directory."""

    body, entries = before, []
    for name, data, *kind in blocks:
        head = struct.pack("<HH", 0, kind[0] if kind else SEF_TYPES.get(name, 0x0BA1))
        entries.append((head, len(body), 8 + len(name) + len(data)))
        body += head + struct.pack("<I", len(name)) + name + data
    directory = (
        b"SEFH"
        + struct.pack("<II", 107, len(entries))
        + b"".join(head + struct.pack("<II", len(body) - at, size) for head, at, size in entries)
    )
    return body + directory + struct.pack("<I", len(directory)) + b"SEFT"


def read_sef(data: bytes) -> list[tuple[bytes, bytes]]:
    """(name, data) of every block, found the way a SEF reader (ExifTool) finds them:
    from the end, through the directory's offsets."""

    assert data.endswith(b"SEFT")
    (size,) = struct.unpack_from("<I", data, len(data) - 8)
    directory = len(data) - 8 - size
    assert data[directory : directory + 4] == b"SEFH"
    (count,) = struct.unpack_from("<I", data, directory + 8)
    found = []
    for index in range(count):
        entry = directory + 12 + 12 * index
        back, length = struct.unpack_from("<II", data, entry + 4)
        block = data[directory - back : directory - back + length]
        assert block[:4] == data[entry : entry + 4]
        (name,) = struct.unpack_from("<I", block, 4)
        found.append((block[8 : 8 + name], block[8 + name :]))
    return found


XYZ = _box(b"\xa9xyz", struct.pack(">HH", 14, 0) + b"+50.45+030.52/")


def test_a_samsung_motion_photo_keeps_its_video_without_a_place():
    """A Samsung motion photo keeps its MP4 in a SEF trailer.
    The EXIF GPS and the MP4's place go like Google's; the video stays where every
    SEF offset still finds it; a block that may name a place (MCC_Data: the network's
    country) goes with its entry, never the place."""

    mp4 = _mp4(XYZ)
    stamp = b"1700000000000"
    data = located("JPEG", xmp=False) + _sef(
        (b"MotionPhoto_Data", mp4), (b"Image_UTC_Data", stamp), (b"MCC_Data", b"255")
    )
    assert locations.names_place(data, "image/jpeg")

    stripped = locations.strip(data, "image/jpeg")

    assert stripped is not None and len(stripped) == len(data)
    assert not locations.names_place(stripped, "image/jpeg")
    with Image.open(io.BytesIO(stripped)) as image:
        assert dict(image.getexif().get_ifd(GPS)) == {}
        assert image.getexif()[MAKE] == "Fictional Camera"
    free = struct.pack(">I", len(XYZ)) + b"free" + bytes(len(XYZ) - 8)
    assert read_sef(stripped) == [
        (b"MotionPhoto_Data", mp4.replace(XYZ, free)),
        (b"Image_UTC_Data", stamp),
    ]
    assert b"+50.45" not in stripped and b"MCC_Data" not in stripped
    # Without a place anywhere, the trailer comes back as it was.
    clean = located("JPEG", xmp=False) + _sef(
        (b"MotionPhoto_Data", _mp4()), (b"Image_UTC_Data", stamp)
    )
    out = locations.strip(clean, "image/jpeg")
    jpeg = len(located("JPEG", xmp=False))
    assert out is not None and out[jpeg:] == clean[jpeg:]


def test_a_samsung_block_that_may_name_a_place_goes_never_the_place():
    """Whatever cannot be read as free of a place goes: an unknown block, an MP4 whose
    place is where it is not known, a time that is not a number, a known name on
    another block's type (a reader goes by the type), bytes no block holds.
    The photo is still packed without its location; nothing is named."""

    in_ilst = _box(b"meta", b"\x00" * 4 + _box(b"hdlr", b"\x00" * 24) + _box(b"ilst", XYZ))
    jpeg = located("JPEG", xmp=False)
    for blocks, left in (
        (((b"MotionPhoto_Data", _mp4()), (b"Food_Info", _exif().tobytes())), [b"MotionPhoto_Data"]),
        (((b"MotionPhoto_Data", _mp4(in_ilst)), (b"Image_UTC_Data", b"17")), [b"Image_UTC_Data"]),
        (((b"MotionPhoto_Data", _mp4(after=_box(b"wxyz", b""))),), []),
        (((b"Image_UTC_Data", b"+50.45+030.52"),), []),
        (
            ((b"MotionPhoto_Data", _mp4()), (b"Image_UTC_Data", b"255", 0x0AA1)),
            [b"MotionPhoto_Data"],
        ),
        (((b"MotionPhoto_Data", _mp4(), 0x0AA1),), []),
    ):
        data = jpeg + _sef(*blocks)
        assert locations.names_place(data, "image/jpeg")
        out = locations.strip(data, "image/jpeg")
        assert out is not None and len(out) == len(data)
        assert [name for name, _data in read_sef(out)] == left
        assert b"+50.45" not in out and b"Exif\x00\x00" not in out[len(jpeg) :]
        assert not locations.names_place(out, "image/jpeg")
    # Bytes between the picture and the first block that no entry names.
    data = jpeg + _sef((b"Image_UTC_Data", b"17"), before=b"loci+50.45")
    assert locations.names_place(data, "image/jpeg")
    out = locations.strip(data, "image/jpeg")
    assert out is not None and b"+50.45" not in out
    assert read_sef(out) == [(b"Image_UTC_Data", b"17")]


def _pointer(at: int, length: int) -> bytes:
    return b"mpv2" + struct.pack(">II", at, length)


def test_a_samsung_mpv2_block_points_at_its_video():
    """Some Samsung files keep the MP4 right after the picture and a 12-byte
    ``MotionPhoto_Data`` (``mpv2``, its offset and size) in the trailer. The pointer
    is followed only to an MP4 of the trailer that no other block holds."""

    jpeg = located("JPEG", xmp=False)
    mp4 = _mp4(XYZ)
    data = jpeg + _sef((b"MotionPhoto_Data", _pointer(len(jpeg), len(mp4))), before=mp4)
    assert locations.names_place(data, "image/jpeg")
    out = locations.strip(data, "image/jpeg")
    assert out is not None and len(out) == len(data)
    assert read_sef(out) == [(b"MotionPhoto_Data", _pointer(len(jpeg), len(mp4)))]
    assert out[len(jpeg) + 4 : len(jpeg) + 8] == b"ftyp" and b"+50.45" not in out

    # An MP4 before the trailer (in a JPEG segment) is not the trailer's.
    plain = io.BytesIO()
    Image.new("RGB", (32, 24), "teal").save(plain, "JPEG")
    inner = plain.getvalue()[:2] + _segment(0xE9, _mp4()) + plain.getvalue()[2:]
    at = inner.index(_mp4())
    out = locations.strip(
        inner + _sef((b"MotionPhoto_Data", _pointer(at, len(_mp4())))), "image/jpeg"
    )
    assert out is not None and read_sef(out) == [] and out[: len(inner)] == inner

    # An MP4 that a block holds already, or that another pointer took first.
    held = jpeg + _sef((b"MotionPhoto_Data", _mp4()))
    inside = len(jpeg) + 8 + len(b"MotionPhoto_Data")
    data = jpeg + _sef(
        (b"MotionPhoto_Data", _mp4()), (b"MotionPhoto_Data", _pointer(inside, len(_mp4())))
    )
    out = locations.strip(data, "image/jpeg")
    assert out is not None and read_sef(out) == read_sef(held)
    twice = _pointer(len(jpeg), len(mp4))
    data = jpeg + _sef((b"MotionPhoto_Data", twice), (b"MotionPhoto_Data", twice), before=mp4)
    out = locations.strip(data, "image/jpeg")
    assert out is not None and read_sef(out) == [(b"MotionPhoto_Data", twice)]


def test_a_samsung_trailer_after_a_png_loses_what_may_name_a_place():
    """ExifTool reads the same trailer after a PNG's IEND. Its blocks go by the
    same rule; a pointer (``mpv2``) is not followed there, as a rewritten chunk may move
    what it points at; a trailer that does not read is named."""

    out = io.BytesIO()
    Image.new("RGB", (16, 16), "teal").save(out, "PNG", exif=_exif())
    png = out.getvalue()
    data = png + _sef((b"Image_UTC_Data", b"17"), (b"MCC_Data", b"255"))
    assert locations.names_place(data, "image/png")
    stripped = locations.strip(data, "image/png")
    assert stripped is not None and not locations.names_place(stripped, "image/png")
    assert read_sef(stripped) == [(b"Image_UTC_Data", b"17")] and b"MCC_Data" not in stripped
    with Image.open(io.BytesIO(stripped)) as image:
        assert dict(image.getexif().get_ifd(GPS)) == {}
    for at in (len(png), 0):  # from the file's start, or from the trailer's
        pointer = _pointer(at, len(_mp4()))
        trailer = _sef((b"MotionPhoto_Data", pointer), before=_mp4())
        stripped = locations.strip(png + trailer, "image/png")
        assert stripped is not None and read_sef(stripped) == [] and b"ftyp" not in stripped
    # A clean MP4 in a block stays; a directory that does not add up is named.
    stripped = locations.strip(png + _sef((b"MotionPhoto_Data", _mp4())), "image/png")
    assert stripped is not None and read_sef(stripped) == [(b"MotionPhoto_Data", _mp4())]
    broken = bytearray(_sef((b"Image_UTC_Data", b"17"), (b"MCC_Data", b"255")))
    struct.pack_into("<I", broken, broken.rfind(b"SEFH") + 8, 3)
    junk = _sef((b"Image_UTC_Data", b"17")) + b"\x00\x00junk"
    for trailer in (bytes(broken), junk):
        assert locations.strip(png + trailer, "image/png") is None


def test_a_samsung_trailer_that_does_not_read_is_named():
    """A trailer that holds a SEF directory but does not read the way ExifTool
    reads it (offsets outside it, blocks on top of each other, heads that differ, more
    after ``SEFT`` such as Sound & Shot's QDIO block) stays out and is named, like every
    photo that cannot be changed safely."""

    jpeg = located("JPEG", xmp=False)
    good = _sef((b"Image_UTC_Data", b"17"), (b"MCC_Data", b"255"))
    directory = good.rfind(b"SEFH")
    too_far = bytearray(good)
    struct.pack_into("<I", too_far, directory + 16, len(jpeg) + directory + 1)
    # Two entries of one type on one block: only the overlap check refuses it.
    overlapping = bytearray(_sef((b"Image_UTC_Data", b"17"), (b"Image_UTC_Data", b"18")))
    at = overlapping.rfind(b"SEFH")
    struct.pack_into("<I", overlapping, at + 28, struct.unpack_from("<I", overlapping, at + 16)[0])
    marked = bytearray(good)  # entry and block alike, but not "00 00"
    marked[0] = marked[directory + 12] = 1
    unlike = bytearray(good)  # the block's head is not its entry's
    unlike[2] ^= 1
    qdio = b"QDIO" + struct.pack("<IIII", 101, 1, 0, 0) + struct.pack("<I", 20) + b"QDIO"
    for trailer in (
        bytes(too_far),
        bytes(overlapping),
        bytes(marked),
        bytes(unlike),
        good[:-8] + struct.pack("<I", 7) + b"SEFT",
        good + qdio + b"BS",
        good + b"\x00\x00junk",
    ):
        assert locations.strip(jpeg + trailer, "image/jpeg") is None, trailer[-12:]
        with pytest.raises(locations.Unsafe):  # not "names no place"
            locations.names_place(jpeg + trailer, "image/jpeg")


def test_an_avif_xmp_box_loses_its_place():
    """XMP may sit in a top-level ``uuid`` box; any other unknown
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
    """One rule for an AVIF's and a motion photo's top-level boxes."""

    xyz = _box(b"\xa9xyz", struct.pack(">HH", 14, 0) + b"+50.45+030.52/")
    loci = _box(b"loci", b"\x00" * 6 + b"Poltava\x00" + b"\x00" * 12)
    in_ilst = _box(b"meta", b"\x00" * 4 + _box(b"hdlr", b"\x00" * 24) + _box(b"ilst", xyz))
    exif_in_free = _box(b"free", _exif().tobytes())
    jpeg = located("JPEG", xmp=False)
    bare_tiff = _exif().tobytes()[6:]
    padded_tiff = bare_tiff + b"\x00" * (-len(bare_tiff) % 4)  # Brands by length
    # An ASCII packet passes as brands.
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
    """The padding check must not copy the rest of the block per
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
    """NULs after the last IIM record are padding (ExifTool and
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
    """A bare TIFF after the picture, and an EXIF segment nested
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
@pytest.mark.parametrize("keep", [False, True])
async def test_offline_original_is_named_even_after_a_clean_check(owner, stores, keep):
    assert (await upload(owner, _plain_jpeg(), "main.jpg"))[0] == 201
    assert (await owner.ok("GET", "/api/export/photos-left-out"))["photos"] == []
    (original,) = stores[0].root.glob("*/*.orig")
    offline = original.rename(original.with_suffix(".offline"))
    query = f"/api/export/photos-left-out?keep_locations={str(keep).lower()}"
    check = await owner.ok("GET", query)
    assert [(p["file_name"], p["reason"]) for p in check["photos"]] == [("main.jpg", "unavailable")]
    offline.rename(original)
    assert (await owner.ok("GET", query))["photos"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("keep", [False, True])
async def test_zip_reports_files_lost_after_preflight(owner, stores, keep):
    assert (await upload(owner, b"%PDF-1.4 a scan", "scan.pdf", kind="scan"))[0] == 201
    (original,) = stores[0].root.glob("*/*.orig")
    assert (await upload(owner, unreadable_location(), "odd.jpg"))[0] == 201
    await owner.ok("GET", "/api/export/photos-left-out")
    original.rename(original.with_suffix(".offline"))
    with await _export(owner, keep=keep) as archive:
        assert "media/scan.pdf" not in archive.namelist()
        assert "unavailable" in archive.comment.decode()
        assert "media/scan.pdf" in archive.comment.decode()
        assert ("media/odd.jpg" in archive.comment.decode()) is not keep
    page = await owner.ok("GET", f"/api/export/photos-left-out?keep_locations={str(keep).lower()}")
    assert page["total"] == 2
    reasons = {p["file_name"]: p["reason"] for p in page["photos"]}
    assert reasons["scan.pdf"] == "unavailable"
    assert ("odd.jpg" in reasons) is not keep


@pytest.mark.asyncio
async def test_unreadable_original_is_reported_without_aborting_the_zip(owner, stores):
    assert (await upload(owner, _plain_jpeg(), "unreadable.jpg"))[0] == 201
    (original,) = stores[0].root.glob("*/*.orig")
    # Opening a directory as a file raises OSError regardless of the runner's permissions.
    original.rename(original.with_suffix(".offline"))
    original.mkdir()
    page = await owner.ok("GET", "/api/export/photos-left-out")
    assert [(p["file_name"], p["reason"]) for p in page["photos"]] == [
        ("unreadable.jpg", "unavailable")
    ]
    with await _export(owner) as archive:
        assert "media/unreadable.jpg" not in archive.namelist()
        assert "media/unreadable.jpg" in archive.comment.decode()
        assert "unavailable" in archive.comment.decode()


def test_a_list_too_long_for_the_zip_comment_ends_in_a_mark():
    names = [f"media/{'ф' * 190}{number}.jpg" for number in range(400)]  # the limit is in bytes

    comment = files.summary(False, names)

    # A longer one zipfile would cut mid-name, and no mark would arrive.
    assert len(comment.encode()) <= 0xFFFF
    assert comment.split("\n")[-1] == "…"
    assert comment.startswith("Familyinator3000 export: photo locations removed; 400 photos")


@pytest.mark.asyncio
async def test_a_photo_that_cannot_be_stripped_stays_out_and_is_named(owner, stores):
    status, _ = await upload(owner, located("PNG"), "garden.png")
    assert status == 201
    broken = unreadable_location()
    status, _ = await upload(owner, broken, "odd.jpg")
    assert status == 201

    archive = await _export(owner, keep=False)

    assert "media/odd.jpg" not in archive.namelist()
    assert locations.strip(_member(archive, "garden.png"), "image/png") is not None
    assert not locations.names_place(_member(archive, "garden.png"), "image/png")
    assert archive.comment.decode().splitlines() == [
        (
            "Familyinator3000 export: photo locations removed; 1 photo left out because its "
            'location could not be removed safely ("Keep photo locations" includes it):'
        ),
        "media/odd.jpg",
    ]

    kept = await _export(owner, keep=True)
    assert _member(kept, "odd.jpg") == broken
    assert kept.comment.decode() == files.SUMMARY_KEPT


_PLACE = b"<rdf><exif:GPSLatitude>50,27N</exif:GPSLatitude></rdf>"


def _with_segment(segment: bytes) -> bytes:
    plain = _plain_jpeg()
    return plain[:2] + segment + plain[2:]


async def _left_out(member: Member) -> tuple[list[dict], list[int]]:
    """Every photo the check names, page by page as the dialog asks, and what each page read."""

    photos, checked, after = [], [], ""
    while True:
        page = await member.ok("GET", f"/api/export/photos-left-out{after}")
        photos += page["photos"]
        checked.append(page["checked"])
        if page["next"] is None:
            assert sum(checked) == page["total"]
            return photos, checked
        after = f"?after={page['next']}"


@pytest.mark.asyncio
async def test_the_photos_an_export_leaves_out_are_named_before_it(owner, stores):
    plain = _plain_jpeg()
    fixed = _with_segment(_segment(0xFE, _PLACE))
    for data, name in (
        (located("PNG"), "garden.png"),
        (unreadable_location(), "odd.jpg"),
        (fixed, "comment.jpg"),
        (plain, "plain.jpg"),
        (b"%PDF-1.4 a scan", "scan.pdf"),
    ):
        kind = "scan" if name.endswith(".pdf") else "photo"
        status, answer = await upload(owner, data, name, kind=kind)
        assert status == 201, answer

    photos, _checked = await _left_out(owner)

    assert {photo["file_name"]: photo["reason"] for photo in photos} == {
        "odd.jpg": "unreadable", "comment.jpg": "fixed",
    }  # fmt: skip
    # Exactly those stay out of the ZIP.
    packed = {name.removeprefix("media/") for name in (await _export(owner)).namelist()}
    assert packed == {"gedcom.ged", "garden.png", "plain.jpg", "scan.pdf"}


@pytest.mark.parametrize(
    ("build", "content_type", "reason"),
    [
        (lambda: _plain_jpeg() + _PLACE, "image/jpeg", "fixed"),
        (lambda: _with_segment(_segment(0xEC, b"Exif\x00\x00II*\x00")), "image/jpeg", "fixed"),
        (lambda: _with_segment(_segment(0xFE, _PLACE)), "image/jpeg", "fixed"),
        (lambda: located("AVIF") + _box(b"zzzz", b"more"), "image/avif", "fixed"),
        (unreadable_location, "image/jpeg", "unreadable"),
        (lambda: _plain_jpeg()[:40], "image/jpeg", "unreadable"),
    ],
    ids=["after the picture", "another segment", "a comment", "unknown box", "EXIF", "cut off"],
)
def test_why_a_location_stays(build, content_type, reason):
    assert locations.take_out(build(), content_type) == (None, reason)


@pytest.mark.asyncio
async def test_a_full_page_is_not_the_last(owner, stores, monkeypatch):
    from app.application.exports import left_out

    monkeypatch.setattr(left_out, "PAGE", 2)
    for number in range(3):
        await upload(owner, unreadable_location(), f"odd-{number}.jpg")
    # The second time every answer is remembered.
    for _time in range(2):
        photos, checked = await _left_out(owner)
        assert (len(photos), checked) == (3, [2, 1])


@pytest.mark.asyncio
async def test_a_large_archive_is_checked_in_pages(owner, api_database, stores, monkeypatch):
    from app.application.exports import left_out

    monkeypatch.setattr(left_out, "BUDGET", 0)
    for number in range(3):
        await upload(owner, unreadable_location(), f"odd-{number}.jpg")
    stranger = await member(api_database, "stranger")
    await upload(stranger, unreadable_location(), "theirs.jpg")

    photos, checked = await _left_out(owner)

    assert checked == [1, 1, 1]
    assert [photo["file_name"] for photo in photos] == ["odd-0.jpg", "odd-1.jpg", "odd-2.jpg"]
    # Asked again, it is remembered: one page.
    assert (await _left_out(owner))[1] == [3]


@pytest.mark.parametrize(
    ("version", "name"), [("7.0", "export.gdz"), ("5.5.1", "export.zip")], ids=["7.0", "5.5.1"]
)
@pytest.mark.asyncio
async def test_importing_the_export_lists_the_photo_left_out_as_missing(
    owner, api_database, stores, version, name
):
    family = lines(
        "0 @I1@ INDI", "1 NAME Taras /Bilyk/", "1 SEX M", "1 OBJE @M1@", "1 OBJE @M2@",
        "0 @M1@ OBJE", "1 FILE media/odd.jpg", "2 FORM jpg",
        "0 @M2@ OBJE", "1 FILE media/garden.png", "2 FORM png",
    ).encode()  # fmt: skip
    package = zipped(
        {
            "family.ged": family,
            "media/odd.jpg": unreadable_location(),
            "media/garden.png": located("PNG"),
        }
    )
    done = await imported(owner, api_database, stores, package, "family.zip")
    assert done["status"] == "done", done

    query = f"/api/export/gedcom?version={version}&with_media=true"
    status, _headers, exported = await app_request_raw(
        "GET", query, headers={"authorization": f"Bearer {owner.token}"}, client_host=owner.host
    )
    assert status == 200, exported[:300]
    other = await member(api_database, f"left-out-{version}".replace(".", ""))
    done = await imported(other, api_database, stores, exported, name)

    assert done["status"] == "done", done
    listed = await other.ok("GET", "/api/missing-media")
    (item,) = listed["items"]
    assert item["path"] == "media/odd.jpg"
    assert [(t["kind"], t["label"]) for t in item["targets"]] == [("person", "Taras Bilyk")]
    media = await other.ok("GET", "/api/media")
    assert media["total"] == 1


@pytest.mark.asyncio
async def test_the_export_no_longer_names_a_samsung_motion_photo(owner, stores):
    """Before, its trailer was unknown, so the photo went out with its
    location and only the summary named it."""

    xyz = _box(b"\xa9xyz", struct.pack(">HH", 14, 0) + b"+50.45+030.52/")
    original = located("JPEG", xmp=False) + _sef((b"MotionPhoto_Data", _mp4(xyz)))
    status, _ = await upload(owner, original, "20240601_120000.jpg")
    assert status == 201

    archive = await _export(owner, keep=False)

    packed = _member(archive, "20240601_120000.jpg")
    assert archive.comment.decode() == files.SUMMARY_REMOVED
    with Image.open(io.BytesIO(packed)) as image:
        assert dict(image.getexif().get_ifd(GPS)) == {}
    assert [(name, data[4:8]) for name, data in read_sef(packed)] == [
        (b"MotionPhoto_Data", b"ftyp")
    ]
    assert b"+50.45" not in packed
