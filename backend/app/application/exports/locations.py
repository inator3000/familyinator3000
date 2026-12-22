"""Where a photo was taken, taken out of a copy of its file for an export.

A phone writes the place into the photo: the EXIF GPS block, and in XMP the
``exif:GPS…`` properties and the IPTC location fields. The archive keeps
every original byte for byte; a GEDZIP leaves it, so the export removes the
place from the copy it packs unless the user keeps it.

The pixels are never decoded or re-encoded. Every change is made where the
metadata stands and keeps its length (a removed EXIF entry leaves the IFD
shorter by one entry and zeros behind it; a removed XMP property becomes
spaces), so offsets inside the file (a JPEG's second picture, an AVIF's
items) stay right and PNG chunks only need their CRC again. JPEG, PNG, WebP
and AVIF are handled (the photo types the archive takes). A file whose
metadata cannot be read the way the format says, or that still names a
place afterwards, is not changed: ``strip`` answers ``None`` and the export
leaves it out and says so.
"""

from __future__ import annotations

import re
import struct
import zlib
from collections import defaultdict
from io import BytesIO
from itertools import pairwise

from PIL import Image

GPS_IFD = 0x8825
XMP_TAG = 700  # TIFF XMLPacket
_EXIF_ID = b"Exif\x00\x00"
_XMP_ID = b"http://ns.adobe.com/xap/1.0/\x00"
_XMP_EXTENSION_ID = b"http://ns.adobe.com/xmp/extension/\x00"
_TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}
_MAX_IFDS = 8
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_HIDDEN = (
    _EXIF_ID,
    b"II*\x00",
    b"MM\x00*",
    _PNG_SIGNATURE,
    b"eXIf",
    b"iTXt",
    b"zTXt",
    b"tEXt",
    b"\xff\xd8\xff",
    b"RIFF",
    b"ftyp",
)
# The same inside an ISO box, where ``ftyp`` is the file's own.
_BINARY_HIDDEN = tuple(marker for marker in _HIDDEN if marker != b"ftyp")  # fmt: skip

# XMP properties that say where: any ``GPS…`` property (``exif:GPSLatitude``,
# a drone's ``GpsLatitude``) and the IPTC location fields. A name only starts
# where a run of name characters starts, so a long run is read once, not once
# per character: every scan here is linear in the packet (it comes from an
# untrusted file and is scanned on the export's request path).
_NAME = (
    rb"(?<![\w.:-])(?!xmlns:)(?:[A-Za-z_][\w.-]*+:[Gg][Pp][Ss][\w.-]*+"
    rb"|Iptc4xmpCore:(?:Location|CountryCode)|photoshop:(?:City|State|Country)"
    rb"|Iptc4xmpExt:Location(?:Created|Shown))(?![\w.-])"
)
_XMP_OPEN = re.compile(rb"<(" + _NAME + rb")")
_XMP_ATTRIBUTE = re.compile(rb"(?<=\s)" + _NAME + rb"\s*+=\s*+([\"'])")
_XMP_LEFT = re.compile(_NAME)
# Far above any camera's packet (a JPEG segment holds 64 KiB); larger is not read.
MAX_XMP = 4 * 1024 * 1024


class Unsafe(Exception):
    """The metadata does not read the way its format says."""


class Elsewhere(Unsafe):
    """A place, or a block that may hold one, stands in a part that is never edited."""


# Why a photo keeps its location: it stands where it cannot be taken out (a comment, a
# signed block, data after the picture), or the metadata does not read as its format says.
FIXED = "fixed"
UNREADABLE = "unreadable"


def _end_tag(packet: bytes, name: bytes, start: int) -> int:
    """Where ``</name>`` ends after ``start`` (not ``</nameRef>``); ``Unsafe`` without one."""

    at = start
    while (at := packet.find(b"</" + name, at)) >= 0:
        after = at + 2 + len(name)
        follow = packet[after : after + 1]
        if follow == b">" or follow.isspace():
            end = packet.find(b">", after)
            if end < 0:
                break
            return end + 1
        at = after
    raise Unsafe("XMP element without its end")


def scrub_xmp(packet: bytes) -> bytes:
    """The XMP packet with every location property turned into spaces (same length).

    An element is blanked from its start tag to its end tag, an attribute with its
    value; one that does not end is ``Unsafe`` at once."""

    if len(packet) > MAX_XMP:
        raise Unsafe("XMP packet too large")
    out = bytearray(packet)
    done = 0
    for match in _XMP_OPEN.finditer(packet):
        if match.start() < done:
            continue  # inside an element already blanked
        tag_end = packet.find(b">", match.end())
        if tag_end < 0:
            raise Unsafe("XMP tag without its end")
        if packet[tag_end - 1 : tag_end] == b"/":
            done = tag_end + 1
        else:
            done = _end_tag(packet, match.group(1), tag_end)
        out[match.start() : done] = b" " * (done - match.start())
    packet = bytes(out)
    for match in _XMP_ATTRIBUTE.finditer(packet):
        quote = packet.find(match.group(1), match.end())
        if quote < 0:
            raise Unsafe("XMP attribute without its end")
        out[match.start() : quote + 1] = b" " * (quote + 1 - match.start())
    return bytes(out)


def _xmp_names_place(packet: bytes) -> bool:
    return _XMP_LEFT.search(packet) is not None


# -- EXIF (TIFF) ---------------------------------------------------------------------------------


class _Tiff:
    """A TIFF structure in ``buf[start:end]``; offsets are relative to ``start``."""

    def __init__(self, buf: bytearray, start: int, end: int) -> None:
        if end - start < 8 or end > len(buf):
            raise Unsafe("short TIFF")
        order = bytes(buf[start : start + 2])
        if order == b"II":
            self.order = "<"
        elif order == b"MM":
            self.order = ">"
        else:
            raise Unsafe("TIFF byte order")
        self.buf, self.start, self.end = buf, start, end
        if self.u16(2) != 42:
            raise Unsafe("TIFF magic")

    def _at(self, offset: int, size: int) -> int:
        if offset < 0 or self.start + offset + size > self.end:
            raise Unsafe("TIFF offset out of range")
        return self.start + offset

    def u16(self, offset: int) -> int:
        return struct.unpack_from(self.order + "H", self.buf, self._at(offset, 2))[0]

    def u32(self, offset: int) -> int:
        return struct.unpack_from(self.order + "I", self.buf, self._at(offset, 4))[0]

    def wipe(self, offset: int, size: int) -> None:
        at = self._at(offset, size)
        self.buf[at : at + size] = bytes(size)

    def entries(self, ifd: int) -> list[tuple[int, int, int, int, int]]:
        """(entry offset, tag, type, count, value offset) of each entry of an IFD."""

        count = self.u16(ifd)
        self._at(ifd, 2 + 12 * count + 4)
        found = []
        for index in range(count):
            entry = ifd + 2 + 12 * index
            tag, kind, number = self.u16(entry), self.u16(entry + 2), self.u32(entry + 4)
            size = _TYPE_SIZES.get(kind, 1) * number
            value = entry + 8 if size <= 4 else self.u32(entry + 8)
            found.append((entry, tag, kind, number, value))
        return found

    def ifds(self) -> list[int]:
        found: list[int] = []
        ifd = self.u32(4)
        while ifd and len(found) < _MAX_IFDS:
            if ifd in found:
                raise Unsafe("IFD loop")
            found.append(ifd)
            ifd = self.u32(ifd + 2 + 12 * self.u16(ifd))
        return found

    def drop_entry(self, ifd: int, entry: int) -> None:
        """Remove one entry: the ones after it and the next-IFD offset move up 12 bytes."""

        count = self.u16(ifd)
        tail_end = self._at(ifd, 2 + 12 * count + 4) + 2 + 12 * count + 4
        at = self._at(entry, 12)
        self.buf[at : tail_end - 12] = self.buf[at + 12 : tail_end]
        self.buf[tail_end - 12 : tail_end] = bytes(12)
        self.buf[self._at(ifd, 2) : self._at(ifd, 2) + 2] = struct.pack(self.order + "H", count - 1)

    def strip(self) -> None:
        for ifd in self.ifds():
            for entry, tag, kind, number, value in reversed(self.entries(ifd)):
                if tag == GPS_IFD:
                    gps = self.u32(entry + 8)
                    for _e, _t, gkind, gnumber, gvalue in self.entries(gps):
                        size = _TYPE_SIZES.get(gkind, 1) * gnumber
                        if size > 4:
                            self.wipe(gvalue, size)
                    self.wipe(gps, 2 + 12 * self.u16(gps) + 4)
                    self.drop_entry(ifd, entry)
                elif tag == XMP_TAG:
                    size = _TYPE_SIZES.get(kind, 1) * number
                    at = self._at(value, size)
                    self.buf[at : at + size] = scrub_xmp(bytes(self.buf[at : at + size]))

    def names_place(self) -> bool:
        for ifd in self.ifds():
            for _entry, tag, kind, number, value in self.entries(ifd):
                if tag == GPS_IFD:
                    return True
                if tag == XMP_TAG:
                    size = _TYPE_SIZES.get(kind, 1) * number
                    at = self._at(value, size)
                    if _xmp_names_place(bytes(self.buf[at : at + size])):
                        return True
        return False


def _exif(buf: bytearray, start: int, end: int, apply: bool) -> bool:
    """Strip (``apply``) or look at the EXIF in ``buf[start:end]``; whether it names a place."""

    if bytes(buf[start : start + 6]) == _EXIF_ID:
        start += 6
    tiff = _Tiff(buf, start, end)
    if apply:
        tiff.strip()
    return tiff.names_place()


def _xmp(buf: bytearray, start: int, end: int, apply: bool) -> bool:
    if apply:
        buf[start:end] = scrub_xmp(bytes(buf[start:end]))
    return _xmp_names_place(bytes(buf[start:end]))


# -- IPTC-IIM (Photoshop image resources) ---------------------------------------------------------

_PHOTOSHOP_ID = b"Photoshop 3.0\x00"
_IIM_RESOURCE = 0x0404
# Application records that say where: 2:26/27 content location code and name,
# 2:90 city, 2:92 sub-location, 2:95 province or state, 2:100/101 country code and name.
_IIM_PLACES = frozenset({26, 27, 90, 92, 95, 100, 101})


def _iim(buf: bytearray, start: int, end: int, apply: bool) -> bool:
    """Blank (spaces) the location datasets of IIM records; whether any is left."""

    named = False
    at = start
    while at < end:
        if buf[at] == 0 and not any(buf[at:end]):
            break  # NUL padding to the block's end (no record starts with 0)
        if buf[at] != 0x1C or at + 5 > end:
            raise Unsafe("IIM record")
        record, dataset = buf[at + 1], buf[at + 2]
        (size,) = struct.unpack_from(">H", buf, at + 3)
        at += 5
        if size & 0x8000:  # extended: the next (size & 0x7FFF) bytes give the length
            width = size & 0x7FFF
            if width > 4 or at + width > end:
                raise Unsafe("IIM extended size")
            size = int.from_bytes(buf[at : at + width], "big")
            at += width
        if at + size > end:
            raise Unsafe("IIM size")
        if record == 2 and dataset in _IIM_PLACES:
            if apply:
                buf[at : at + size] = b" " * size
            named = named or bool(bytes(buf[at : at + size]).strip())
        at += size
    return named


def _resources(buf: bytearray, start: int, end: int, apply: bool) -> bool:
    """Photoshop image resources (``8BIM``): the IIM block's location datasets."""

    named = False
    at = start
    while at < end:
        if bytes(buf[at : at + 4]) != b"8BIM" or at + 7 > end:
            raise Unsafe("8BIM resource")
        (resource,) = struct.unpack_from(">H", buf, at + 4)
        name = 1 + buf[at + 6]
        at += 6 + name + (name & 1)
        if at + 4 > end:
            raise Unsafe("8BIM size")
        (size,) = struct.unpack_from(">I", buf, at)
        at += 4
        if at + size > end:
            raise Unsafe("8BIM data")
        if resource == _IIM_RESOURCE:
            named = _iim(buf, at, at + size, apply) or named
        at += size + (size & 1)
    return named


# -- ISO base media boxes (AVIF, a motion photo's MP4) --------------------------------------------

_XMP_UUID = bytes.fromhex("be7acfcb97a942e89c71999491e3afac")
# Where QuickTime and 3GPP keep a place: ©xyz and loci (udta); Apple's keyed one names it.
_ISO_PLACES = (b"\xa9xyz", b"loci")
_ISO_LEFT = (*_ISO_PLACES, b"ISO6709", b"location")
_ISO_CONTAINERS = frozenset({b"moov", b"trak", b"mdia", b"minf", b"udta", b"edts"})


def _iso_places(buf: bytearray, start: int, end: int, apply: bool) -> None:
    """Turn every ``©xyz`` / ``loci`` box under ``buf[start:end]`` into a zeroed ``free``
    box (same length: readers skip it) and scrub XMP ``uuid`` boxes."""

    for kind, body, box_end in _boxes(buf, start, end):
        if kind in _ISO_PLACES:
            if apply:
                # The type sits before the body, or before a 64-bit size.
                at = body - 4 if bytes(buf[body - 4 : body]) == kind else body - 12
                buf[at : at + 4] = b"free"
                buf[body:box_end] = bytes(box_end - body)
        elif kind == b"uuid" and bytes(buf[body : body + 16]) == _XMP_UUID:
            _xmp(buf, body + 16, box_end, apply)
        elif kind in _ISO_CONTAINERS:
            _iso_places(buf, body, box_end, apply)
        elif kind == b"meta":
            # ISO meta is a full box (4 bytes of version and flags); QuickTime's is not.
            inner = body + 4 if bytes(buf[body + 8 : body + 12]) == b"hdlr" else body
            _iso_places(buf, inner, box_end, apply)


def _iso_top(buf: bytearray, start: int, end: int, apply: bool, allowed: frozenset) -> bool:
    """The top-level boxes of an AVIF or a motion photo's MP4: any box not in ``allowed``
    is ``Unsafe``; ``moov`` loses its places, an XMP ``uuid`` is scrubbed, ``free`` and
    ``skip`` hold nothing that may be metadata. Whether a place is left (the AVIF's
    ``meta`` items are read on their own)."""

    named = False
    top = list(_boxes(buf, start, end))
    if sum(kind == b"ftyp" for kind, _body, _end in top) > 1:
        raise Elsewhere("a second file after the first")
    for kind, body, box_end in top:
        if kind not in allowed:
            raise Elsewhere("an unknown top-level box")
        if kind == b"ftyp":
            brands = bytes(buf[body:box_end])
            if not _brands(brands) or _xmp_names_place(brands):
                raise Unsafe("an ftyp that is not brands")
            if any(marker in brands for marker in _ISO_LEFT):
                raise Elsewhere("a place in the ftyp box")
        if kind == b"uuid":
            if bytes(buf[body : body + 16]) != _XMP_UUID:
                raise Elsewhere("an unknown uuid box")
            named = _xmp(buf, body + 16, box_end, apply) or named
        elif kind == b"moov":
            _iso_places(buf, body, box_end, apply)
            piece = bytes(buf[body:box_end])
            if any(marker in piece for marker in _BINARY_HIDDEN):
                raise Elsewhere("metadata in the movie box")
            if any(marker in piece for marker in _ISO_LEFT) or _xmp_names_place(piece):
                named = True
        elif kind in (b"free", b"skip"):
            piece = bytes(buf[body:box_end])
            _check_tail(piece, _BINARY_HIDDEN)
            if any(marker in piece for marker in _ISO_LEFT):
                raise Elsewhere("a place in a free box")
    return named


def _brands(body: bytes) -> bool:
    """Whether an ``ftyp`` body is what it must be: a major brand, a 4-byte version,
    then compatible brands, each four printable characters."""

    if len(body) < 8 or len(body) % 4:
        return False
    brands = [body[at : at + 4] for at in range(0, len(body), 4) if at != 4]
    return all(all(32 <= byte < 127 for byte in brand) for brand in brands)


_MOTION_TOP = frozenset({b"ftyp", b"moov", b"mdat", b"uuid", b"free", b"skip"})


def _motion_photo(buf: bytearray, start: int, apply: bool) -> bool:
    """A JPEG's MP4 after its last picture (Google Motion Photo, Top Shot)."""

    return _iso_top(buf, start, len(buf), apply, _MOTION_TOP)


# Samsung's trailer (SEF) after the last picture: data blocks, then a directory
# that ends the file: ``SEFH``, a version, a count, 12 bytes per block (two zero
# bytes and the block's type, its distance back from ``SEFH``, its size), the
# directory's length and ``SEFT``, all little-endian. A block starts with the same
# four bytes as its entry, then the length of its name and the name; its data
# follows. A reader knows a block by its type; the name only labels it, so a block
# is known by both. A motion photo's MP4 is the data of ``MotionPhoto_Data``, or that
# data is ``mpv2`` and where the MP4 stands in the file (as ExifTool reads it).
_SEF_VIDEO = (0x0A30, b"MotionPhoto_Data")
_SEF_NUMBERS = frozenset({(0x0A01, b"Image_UTC_Data"), (0x0A31, b"MotionPhoto_Version")})


def _sef_blocks(
    buf: bytearray, start: int
) -> tuple[int, list[tuple[int, int, int, tuple[int, bytes]]]]:
    """The directory's offset and (entry, block start, block end, (type, name)) of each block,
    in file order; ``Unsafe`` unless every block lies between ``start`` and the
    directory, apart from the others."""

    end = len(buf)
    if end - start < 20 or bytes(buf[end - 4 :]) != b"SEFT":
        raise Unsafe("SEF end")
    (size,) = struct.unpack_from("<I", buf, end - 8)
    directory = end - 8 - size
    if size < 12 or directory < start or bytes(buf[directory : directory + 4]) != b"SEFH":
        raise Unsafe("SEF directory")
    (count,) = struct.unpack_from("<I", buf, directory + 8)
    if 12 + 12 * count != size:
        raise Unsafe("SEF directory length")
    blocks = []
    for entry in range(directory + 12, directory + size, 12):
        back, length = struct.unpack_from("<II", buf, entry + 4)
        block = directory - back
        if buf[entry : entry + 2] != b"\x00\x00" or not 8 <= length <= back or block < start:
            raise Unsafe("SEF entry")
        (name,) = struct.unpack_from("<I", buf, block + 4)
        if buf[block : block + 4] != buf[entry : entry + 4] or 8 + name > length:
            raise Unsafe("SEF block")
        (kind,) = struct.unpack_from("<H", buf, entry + 2)
        label = bytes(buf[block + 8 : block + 8 + name])
        blocks.append((entry, block, block + length, (kind, label)))
    blocks.sort(key=lambda found: found[1])
    if any(after[1] < before[2] for before, after in pairwise(blocks)):
        raise Unsafe("SEF blocks overlap")
    return directory, blocks


def _sef_video(buf: bytearray, start: int, end: int, apply: bool) -> bool:
    """Whether an MP4 is free of a place (after its places went, when ``apply``)."""

    try:
        if bytes(buf[start + 4 : start + 8]) != b"ftyp":
            return False
        if apply:
            _iso_top(buf, start, end, True, _MOTION_TOP)
        return not _iso_top(buf, start, end, False, _MOTION_TOP)
    except Unsafe, struct.error, IndexError, ValueError:
        return False


def _samsung(buf: bytearray, start: int, apply: bool, pointers: bool = True) -> bool:
    """A Samsung trailer: the motion photo's MP4 loses its places like Google's; a
    block that cannot be shown to name no place (any but the MP4, a time and a
    version number) goes, with its directory entry, and so do bytes no block holds.
    The file keeps its length: the shorter directory moves up to the end, so every
    kept block stays where it was and its entry points at it again. A directory that
    does not read the way ExifTool reads it is ``Unsafe``."""

    directory, blocks = _sef_blocks(buf, start)
    held = [(block, end) for _entry, block, end, _known in blocks]
    kept: list[tuple[int, int, int, tuple[int, bytes]]] = []
    loose: list[tuple[int, int]] = []  # an MP4 that a ``mpv2`` block points at
    for entry, block, end, known in blocks:
        data = bytes(buf[block + 8 + len(known[1]) : end])
        if known in _SEF_NUMBERS:
            if 0 < len(data) <= 20 and data.isdigit():
                kept.append((entry, block, end, known))
            continue
        if known != _SEF_VIDEO:
            continue
        if len(data) == 12 and data.startswith(b"mpv2"):
            if not pointers:
                continue
            at, length = struct.unpack_from(">II", data, 4)
            inside = start <= at and at + length <= directory
            apart = all(at + length <= a or b <= at for a, b in held)
            if inside and apart and _sef_video(buf, at, at + length, apply):
                kept.append((entry, block, end, known))
                loose.append((at, at + length))
                held.append((at, at + length))  # a second pointer to it goes
        elif _sef_video(buf, block + 8 + len(known[1]), end, apply):
            kept.append((entry, block, end, known))
    # What no kept block or MP4 holds may say anything: it goes (zeros).
    spans = sorted([(block, end) for _entry, block, end, _known in kept] + loose)
    gaps, at = [], start
    for a, b in spans:
        gaps.append((at, a))
        at = b
    gaps.append((at, directory))
    if not apply:
        return len(kept) < len(blocks) or any(any(buf[a:b]) for a, b in gaps)
    for a, b in gaps:
        buf[a:b] = bytes(b - a)
    if len(kept) < len(blocks):
        moved = directory + 12 * (len(blocks) - len(kept))
        version = bytes(buf[directory + 4 : directory + 8])
        entries = b"".join(
            bytes(buf[entry : entry + 4]) + struct.pack("<II", moved - block, end - block)
            for entry, block, end, _known in sorted(kept)
        )
        tail = b"SEFH" + version + struct.pack("<I", len(kept)) + entries
        buf[directory:] = bytes(moved - directory) + tail + struct.pack("<I", len(tail)) + b"SEFT"
    return False


# -- JPEG -----------------------------------------------------------------------------------------

# An EXIF or XMP segment anywhere (a thumbnail's, inside another segment).
_APP1 = re.compile(
    rb"\xff\xe1..(?:" + re.escape(_EXIF_ID) + rb"|" + re.escape(_XMP_ID) + rb")", re.DOTALL
)
# A marker inside entropy-coded data: FF, then neither a stuffed 00 nor a restart.
_SCAN_END = re.compile(rb"\xff[^\x00\xd0-\xd7]")
_STANDALONE = frozenset({0x01, *range(0xD0, 0xD8)})
_MPF_ID = b"MPF\x00"
# A segment's own bytes may hold a plain thumbnail (C2PA's, a JFXX one): that names no place,
# and one with metadata still shows by its EXIF, XMP, Photoshop or APP1 marks.
_SEGMENT_HIDDEN = (
    *(marker for marker in _BINARY_HIDDEN if marker != b"\xff\xd8\xff"),
    _PHOTOSHOP_ID,
    b"8BIM",
)
_JUMBF_APP11 = 0xEB
_JUMBF_ID = b"JP"
_JUMBF_HEADER = 16  # CI, En, Z, LBox, TBox: on every segment of a box


def _jpeg_segments(data: bytes, at: int):
    """(marker, payload start, payload end) of one picture's segments from its SOI;
    the walk ends after EOI and gives the offset there as ``("end", at, at)``."""

    if data[at : at + 2] != b"\xff\xd8":
        raise Unsafe("JPEG start")
    at += 2
    while True:
        if at + 2 > len(data) or data[at] != 0xFF:
            raise Unsafe("JPEG marker")
        marker = data[at + 1]
        if marker == 0xFF:  # fill byte
            at += 1
            continue
        if marker == 0xD9:  # EOI
            yield "end", at + 2, at + 2
            return
        if marker in _STANDALONE:
            at += 2
            continue
        if at + 4 > len(data):
            raise Unsafe("JPEG segment")
        (length,) = struct.unpack_from(">H", data, at + 2)
        end = at + 2 + length
        if length < 2 or end > len(data):
            raise Unsafe("JPEG segment length")
        yield marker, at + 4, end
        at = end
        if marker == 0xDA:  # SOS: entropy-coded data up to the next marker
            found = _SCAN_END.search(data, at)
            if found is None:
                raise Unsafe("JPEG scan without an end")
            at = found.start()


def _segment_names_place(marker: int, body: bytes) -> bool:
    """A segment that is never edited (COM, the other APPn, C2PA's signed APP11): the
    text of an XMP location in it, or a metadata block no reader here can take out."""

    if marker == 0xE2 and body.startswith(_MPF_ID):
        body = body[len(_MPF_ID) + 4 :]  # its own TIFF header, a table of offsets
    if any(hidden in body for hidden in _SEGMENT_HIDDEN):
        raise Elsewhere("metadata inside another segment")
    return _xmp_names_place(body)


def _split_names_place(segments: dict[int, list[bytes]]) -> bool:
    """A property split across two segments of one kind: a C2PA box runs over several."""

    for marker, bodies in segments.items():
        if marker == _JUMBF_APP11:
            bodies = [b[_JUMBF_HEADER:] if b.startswith(_JUMBF_ID) else b for b in bodies]
        if _xmp_names_place(b"".join(bodies)):
            return True
    return False


def _jpeg(buf: bytearray, apply: bool) -> bool:
    """Every picture in the file (a camera's MPO preview, a phone's HDR gain map
    after the first), segment by segment: APP1 EXIF and XMP are stripped, and any
    other segment that holds a location makes the file one that cannot be cleaned;
    an MPF index (APP2, a TIFF structure of offsets) names no place. After the last
    picture, a motion photo's MP4 (Google's) or Samsung's trailer is read box by
    box or block by block; other bytes there stay unless they may hide metadata."""

    data = bytes(buf)
    named = False
    extended: list[tuple[int, int]] = []
    never_edited: dict[int, list[bytes]] = defaultdict(list)
    seen: set[int] = set()
    at = 0
    while True:
        for marker, start, end in _jpeg_segments(data, at):
            if marker == "end":
                at = start
                break
            body = data[start:end]
            if marker == 0xED and body.startswith(_PHOTOSHOP_ID):
                named = _resources(buf, start + len(_PHOTOSHOP_ID), end, apply) or named
                continue
            if marker == 0xE1:
                seen.add(start - 4)
                if body.startswith(_EXIF_ID):
                    named = _exif(buf, start + len(_EXIF_ID), end, apply) or named
                    continue
                if body.startswith(_XMP_ID):
                    named = _xmp(buf, start + len(_XMP_ID), end, apply) or named
                    continue
                if body.startswith(_XMP_EXTENSION_ID):
                    chunk = start + len(_XMP_EXTENSION_ID) + 40  # GUID, full length, offset
                    extended.append((chunk, end))
                    named = _xmp(buf, chunk, end, apply) or named
                    continue
            if marker != 0xDA:  # SOS: only the scan's header
                named = _segment_names_place(marker, body) or named
                never_edited[marker].append(body)
        if data[at : at + 2] != b"\xff\xd8":
            break  # no further picture
    if extended and _xmp_names_place(b"".join(bytes(buf[a:b]) for a, b in extended)):
        named = True  # a property split across two chunks
    if _split_names_place(never_edited):
        named = True
    if any(found.start() not in seen for found in _APP1.finditer(data)):
        raise Elsewhere("EXIF or XMP inside another segment")
    if data.endswith(b"SEFT"):
        named = _samsung(buf, at, apply) or named
    elif data[at + 4 : at + 8] == b"ftyp":
        named = _motion_photo(buf, at, apply) or named
    elif b"SEFH" in data[at:] or b"SEFT" in data[at:]:
        # Samsung's trailer with more after it (Sound & Shot's QDIO, the Gallery's junk).
        raise Elsewhere("a Samsung trailer that does not end the file")
    else:
        _check_tail(data[at:])
    return named


def _check_tail(tail: bytes, markers: tuple[bytes, ...] = ()) -> None:
    """Bytes after the picture are kept as they are unless they may hold metadata:
    EXIF (with or without its name), another PNG, a PNG text chunk (compressed XMP),
    another WebP or ISO-BMFF file, or an XMP location."""

    if not tail:
        return
    if any(marker in tail for marker in markers or _HIDDEN) or _xmp_names_place(tail):
        raise Elsewhere("metadata after the picture")


# -- PNG ------------------------------------------------------------------------------------------

_PNG = _PNG_SIGNATURE


def _png_chunks(data: bytes) -> tuple[list[tuple[bytes, bytes]], bytes]:
    """The chunks, and whatever follows ``IEND`` (kept as it is)."""

    if not data.startswith(_PNG):
        raise Unsafe("not a PNG")
    chunks, at = [], len(_PNG)
    while at < len(data):
        if at + 12 > len(data):
            raise Unsafe("PNG chunk")
        (length,) = struct.unpack_from(">I", data, at)
        kind = data[at + 4 : at + 8]
        end = at + 12 + length
        if end > len(data):
            raise Unsafe("PNG chunk length")
        chunks.append((kind, data[at + 8 : at + 8 + length]))
        at = end
        if kind == b"IEND":
            break
    return chunks, data[at:]


def _png_chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def _png_text(kind: bytes, body: bytes) -> tuple[bytes, bytes, object] | None:
    """(keyword, text, how to write a new text back) of a tEXt / zTXt / iTXt chunk."""

    if kind not in (b"tEXt", b"zTXt", b"iTXt"):
        return None
    keyword, sep, rest = body.partition(b"\x00")
    if not sep:
        raise Unsafe("PNG text keyword")
    if kind == b"tEXt":
        return keyword, rest, lambda text: keyword + b"\x00" + text
    if kind == b"zTXt":
        if not rest or rest[0] != 0:
            raise Unsafe("zTXt method")
        return (
            keyword,
            zlib.decompress(rest[1:]),
            lambda text: keyword + b"\x00\x00" + zlib.compress(text),
        )
    if kind == b"iTXt":
        if len(rest) < 2:
            raise Unsafe("iTXt flags")
        flag, method = rest[0], rest[1]
        language, _, rest = rest[2:].partition(b"\x00")
        translated, _, text = rest.partition(b"\x00")
        head = keyword + b"\x00" + bytes((flag, method)) + language + b"\x00" + translated + b"\x00"
        if flag:
            if method != 0:
                raise Unsafe("iTXt method")
            return keyword, zlib.decompress(text), lambda new: head + zlib.compress(new)
        return keyword, text, lambda new: head + new
    return None


def _raw_profile(text: bytes) -> bytearray:
    """ImageMagick's ``Raw profile type …``: a name, a length, then hex."""

    parts = text.split(None, 2)
    if len(parts) != 3:
        raise Unsafe("raw profile")
    data = bytearray(bytes.fromhex(parts[2].decode("ascii")))
    if len(data) != int(parts[1]):
        raise Unsafe("raw profile length")
    return data


def _raw_profile_text(name: bytes, data: bytes) -> bytes:
    hexed = data.hex().encode("ascii")
    rows = b"\n".join(hexed[at : at + 72] for at in range(0, len(hexed), 72))
    return b"\n" + name + b"\n" + str(len(data)).rjust(8).encode() + b"\n" + rows + b"\n"


def _png(data: bytes, apply: bool) -> tuple[bytes, bool]:
    out = [_PNG]
    named = False
    chunks, tail = _png_chunks(data)
    if tail.endswith(b"SEFT"):
        # Samsung's trailer after IEND (ExifTool reads it there too). Its offsets count
        # from its own directory, so it moves with the file; an ``mpv2`` pointer counts
        # from the file's start, which a rewritten chunk may move, so here it goes.
        buf = bytearray(tail)
        named = _samsung(buf, 0, apply, pointers=False)
        tail = bytes(buf)
    elif b"SEFH" in tail or b"SEFT" in tail:
        raise Elsewhere("a Samsung trailer that does not end the file")
    else:
        _check_tail(tail)
    for kind, body in chunks:
        if kind == b"eXIf":
            buf = bytearray(body)
            named = _exif(buf, 0, len(buf), apply) or named
            body = bytes(buf)
        elif (text := _png_text(kind, body)) is not None:
            keyword, value, write = text
            if keyword == b"XML:com.adobe.xmp":
                buf = bytearray(value)
                named = _xmp(buf, 0, len(buf), apply) or named
                body = write(bytes(buf)) if apply else body  # type: ignore[operator]
            elif keyword.lower() in (b"raw profile type exif", b"raw profile type app1",
                                     b"raw profile type xmp", b"raw profile type iptc",
                                     b"raw profile type 8bim"):  # fmt: skip
                profile = _raw_profile(value)
                if keyword.lower().endswith((b"iptc", b"8bim")):
                    if profile.startswith(b"8BIM"):
                        named = _resources(profile, 0, len(profile), apply) or named
                    else:
                        named = _iim(profile, 0, len(profile), apply) or named
                elif keyword.lower().endswith(b"xmp"):
                    named = _xmp(profile, 0, len(profile), apply) or named
                elif profile.startswith(_EXIF_ID) or profile[:2] in (b"II", b"MM"):
                    named = _exif(profile, 0, len(profile), apply) or named
                elif _xmp_names_place(bytes(profile)):
                    raise Elsewhere("APP1 profile with XMP")
                if apply:
                    name = value.split(None, 1)[0]
                    body = write(_raw_profile_text(name, bytes(profile)))  # type: ignore[operator]
        out.append(_png_chunk(kind, body))
    out.append(tail)
    return b"".join(out), named


# -- WebP -----------------------------------------------------------------------------------------


def _webp(buf: bytearray, apply: bool) -> bool:
    if buf[:4] != b"RIFF" or buf[8:12] != b"WEBP":
        raise Unsafe("not a WebP")
    named = False
    (riff,) = struct.unpack_from("<I", buf, 4)
    stop = 8 + riff
    if stop > len(buf):
        raise Unsafe("RIFF size")
    _check_tail(bytes(buf[stop:]))
    at = 12
    while at + 8 <= stop:
        kind = bytes(buf[at : at + 4])
        (size,) = struct.unpack_from("<I", buf, at + 4)
        end = at + 8 + size
        if end > stop:
            raise Unsafe("WebP chunk size")
        if kind == b"EXIF":
            named = _exif(buf, at + 8, end, apply) or named
        elif kind == b"XMP ":
            named = _xmp(buf, at + 8, end, apply) or named
        at = end + (size & 1)
    return named


# -- AVIF (ISO base media file format) ------------------------------------------------------------


def _boxes(buf: bytearray, start: int, end: int):
    at = start
    while at + 8 <= end:
        (size,) = struct.unpack_from(">I", buf, at)
        kind = bytes(buf[at + 4 : at + 8])
        head = 8
        if size == 1:
            if at + 16 > end:
                raise Unsafe("box size")
            (size,) = struct.unpack_from(">Q", buf, at + 8)
            head = 16
        elif size == 0:
            size = end - at
        if size < head or at + size > end:
            raise Unsafe("box size")
        yield kind, at + head, at + size
        at += size


def _avif_items(buf: bytearray) -> list[tuple[str, int, int]]:
    """("exif" | "xmp", start, end) of each metadata item's bytes."""

    top = list(_boxes(buf, 0, len(buf)))
    if (
        sum(kind == b"ftyp" for kind, _s, _e in top) > 1
        or sum(kind == b"meta" for kind, _s, _e in top) > 1
    ):
        raise Elsewhere("a second file after the first")
    meta = next(((s, e) for kind, s, e in top if kind == b"meta"), None)
    if meta is None:
        return []
    kinds: dict[int, str] = {}
    places: dict[int, list[tuple[int, int, int]]] = {}
    idat = None
    for kind, start, end in _boxes(buf, meta[0] + 4, meta[1]):
        if kind == b"idat":
            idat = start
        elif kind == b"iinf":
            version = buf[start]
            at = start + 4 + (2 if version == 0 else 4)
            for ikind, istart, _iend in _boxes(buf, at, end):
                if ikind != b"infe":
                    continue
                iversion = buf[istart]
                if iversion < 2:
                    continue
                at = istart + 4
                if iversion == 2:
                    (item,) = struct.unpack_from(">H", buf, at)
                    at += 2
                else:
                    (item,) = struct.unpack_from(">I", buf, at)
                    at += 4
                item_type = bytes(buf[at + 2 : at + 6])
                if item_type == b"Exif":
                    kinds[item] = "exif"
                elif item_type == b"mime":
                    rest = bytes(buf[at + 6 : _iend])
                    _name, _, rest = rest.partition(b"\x00")
                    content_type = rest.partition(b"\x00")[0]
                    if content_type == b"application/rdf+xml":
                        kinds[item] = "xmp"
        elif kind == b"iloc":
            places.update(_iloc(buf, start, end))
    found = []
    for item, what in kinds.items():
        extents = places.get(item)
        if not extents or len(extents) != 1:
            raise Unsafe("metadata item in pieces")
        method, offset, length = extents[0]
        if method == 1:
            if idat is None:
                raise Unsafe("idat")
            offset += idat
        elif method != 0:
            raise Unsafe("item construction")
        if offset + length > len(buf) or length == 0:
            raise Unsafe("item extent")
        found.append((what, offset, offset + length))
    return found


def _iloc(buf: bytearray, start: int, end: int) -> dict[int, list[tuple[int, int, int]]]:
    version = buf[start]
    at = start + 4
    sizes = buf[at] >> 4, buf[at] & 15, buf[at + 1] >> 4, (buf[at + 1] & 15 if version else 0)
    offset_size, length_size, base_size, index_size = sizes
    at += 2

    def number(width: int) -> int:
        nonlocal at
        if at + width > end:
            raise Unsafe("iloc")
        value = int.from_bytes(buf[at : at + width], "big") if width else 0
        at += width
        return value

    count = number(2 if version < 2 else 4)
    found = {}
    for _ in range(count):
        item = number(2 if version < 2 else 4)
        method = number(2) & 15 if version else 0
        number(2)  # data reference index
        base = number(base_size)
        extents = []
        for _ in range(number(2)):
            number(index_size)
            extents.append((method, base + number(offset_size), number(length_size)))
        found[item] = extents
    return found


# Top-level boxes an AVIF may have; ``uuid`` (XMP) and ``moov`` (a sequence) are read too.
_AVIF_TOP = frozenset({b"ftyp", b"meta", b"mdat", b"free", b"skip", b"uuid", b"moov"})


def _avif(buf: bytearray, apply: bool) -> bool:
    named = _iso_top(buf, 0, len(buf), apply, _AVIF_TOP)
    for what, start, end in _avif_items(buf):
        if what == "exif":
            # The item starts with the offset of the TIFF header after these 4 bytes.
            (skip,) = struct.unpack_from(">I", buf, start)
            named = _exif(buf, start + 4 + skip, end, apply) or named
        else:
            named = _xmp(buf, start, end, apply) or named
    return named


# -- the export's entry ---------------------------------------------------------------------------


def _run(data: bytes, content_type: str, apply: bool) -> tuple[bytes, bool]:
    if content_type == "image/png":
        return _png(data, apply)
    buf = bytearray(data)
    if content_type == "image/jpeg":
        named = _jpeg(buf, apply)
    elif content_type == "image/webp":
        named = _webp(buf, apply)
    elif content_type == "image/avif":
        named = _avif(buf, apply)
    else:
        raise Unsafe("not a photo type")
    return bytes(buf), named


def names_place(data: bytes, content_type: str) -> bool:
    """Whether the file's metadata says where it was taken."""

    return _run(data, content_type, apply=False)[1]


def take_out(data: bytes, content_type: str) -> tuple[bytes | None, str | None]:
    """The file without its location, or why (``FIXED``, ``UNREADABLE``) it cannot be taken
    out safely: the export then leaves the photo out. A file without one comes back as it is."""

    try:
        out, named = _run(data, content_type, apply=True)
        if named or names_place(out, content_type):
            return None, FIXED
        if out != data:
            with Image.open(BytesIO(out)) as image:
                if image.getexif().get_ifd(GPS_IFD):
                    return None, FIXED
    except Elsewhere:
        return None, FIXED
    except Unsafe, struct.error, zlib.error, ValueError, IndexError, OSError:
        return None, UNREADABLE
    return out, None


def strip(data: bytes, content_type: str) -> bytes | None:
    """The file without its location; ``None`` when that cannot be done safely."""

    return take_out(data, content_type)[0]


__all__ = ["FIXED", "UNREADABLE", "names_place", "scrub_xmp", "strip", "take_out"]
