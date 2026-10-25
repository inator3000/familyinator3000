"""What an uploaded file really is, judged by its bytes; image thumbnails,
viewer previews and portrait squares.

The client's ``Content-Type`` and file name are never trusted: an image is
whatever Pillow decodes among the formats below, a PDF is a PDF by its
signature, a text document UTF-8 without NUL bytes that is not markup.
Everything else (HTML, SVG, archives, executables) is refused, so nothing the
server hands back can run in a browser. Which of these a media kind accepts:
a photo is an image, a scan an image or a PDF, a document any of the three.

Every decode runs one at a time (``_DECODE_SLOT``) within a per-format pixel
budget against the container's 1 GiB (thinginator3000's file store, the
same limits): an image is decoded at preview scale, never at full size when
its format can scale while decoding.
"""

from __future__ import annotations

import hashlib
import math
import threading
import unicodedata
import warnings
from dataclasses import dataclass
from io import BytesIO

from PIL import ExifTags, Image, ImageOps, UnidentifiedImageError

from app.application.errors import unsupported_file
from app.application.media.gps import Location, location
from app.domain.text import one_line

# Pillow format name -> the media type the file is served with. HEIC is not
# here: Pillow 12 has no HEIF decoder (phones convert to JPEG on upload).
PHOTO_FORMATS = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
    "AVIF": "image/avif",
}
THUMBNAIL_EDGE = 480
PREVIEW_EDGE = 1600
PORTRAIT_EDGE = 256
# The most pixels an image is decoded at, per format, with one decode at a
# time: a 40 MP RGBA PNG peaks at ~400 MiB; Pillow's WebP and AVIF decoders
# hold several RGBA copies, so they get 16 MP (~330 MiB). A baseline JPEG
# decodes at 1/2 to 1/8 scale (``draft``), so the limit applies to that
# reduced size and a camera's 50-89 MP JPEG fits. A progressive JPEG buffers
# every coefficient at full size before it scales, so it is held to the limit
# on its declared size (40 MP: at most ~320 MiB, even CMYK 4:4:4). Pillow's
# own bomb threshold (89 MP declared) refuses larger files before decoding.
MAX_DECODED_PIXELS = {"JPEG": 40_000_000, "PNG": 40_000_000, "WEBP": 16_000_000, "AVIF": 16_000_000}
_DECODE_SLOT = threading.BoundedSemaphore(1)
VARIANT_TYPE = "image/webp"
PDF_TYPE = "application/pdf"
TEXT_TYPE = "text/plain; charset=utf-8"
IMAGE_TYPES = frozenset(PHOTO_FORMATS.values())
# Which stored types each media kind accepts.
KIND_TYPES = {
    "photo": IMAGE_TYPES,
    "scan": IMAGE_TYPES | {PDF_TYPE},
    "document": IMAGE_TYPES | {PDF_TYPE, TEXT_TYPE},
}

EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/avif": ".avif",
    PDF_TYPE: ".pdf",
    TEXT_TYPE: ".txt",
}


@dataclass(frozen=True)
class Picture:
    """A decoded image: its upright size, its two stored variants and where
    it was taken (its EXIF GPS, if any)."""

    content_type: str
    width: int
    height: int
    thumbnail: bytes
    preview: bytes
    location: Location | None = None


@dataclass(frozen=True)
class Stored:
    """What an upload becomes: its type and, for an image, its variants."""

    content_type: str
    picture: Picture | None = None


@dataclass(frozen=True)
class Box:
    """A rectangle in fractions of the upright image."""

    x: float
    y: float
    w: float
    h: float


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


_STANDALONE_MARKERS = {0x01, *range(0xD0, 0xD9)}  # TEM, RSTn, SOI: no length
_FRAME_MARKERS = set(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}  # SOFn (not DHT, JPG, DAC)
# Baseline, extended and progressive frames (Huffman or arithmetic). Lossless
# and hierarchical frames are refused: libjpeg-turbo ignores the DCT scale in
# lossless mode and writes full-width rows into the buffer ``draft`` shrank.
_DECODABLE_FRAMES = {0xC0, 0xC1, 0xC2, 0xC9, 0xCA}


def _jpeg_layout(data: bytes) -> tuple[int | None, int | None]:
    """The JPEG's frame marker (SOFn) and how many components its first scan
    (SOS) carries; ``None`` for what cannot be read. Segments are skipped by
    their lengths, so the markers of an EXIF thumbnail inside APP1 are never
    mistaken for the image's."""

    frame = None
    position = 2  # after SOI
    while position + 4 <= len(data):
        if data[position] != 0xFF:
            return frame, None
        marker = data[position + 1]
        if marker == 0xFF:  # fill byte
            position += 1
            continue
        if marker in _STANDALONE_MARKERS:
            position += 2
            continue
        if marker in _FRAME_MARKERS and frame is None:
            frame = marker
        if marker == 0xDA:
            return frame, data[position + 4] if position + 4 < len(data) else None
        position += 2 + int.from_bytes(data[position + 2 : position + 4], "big")
    return frame, None


def _open_image(data: bytes) -> tuple[Image.Image, str]:
    """The image and its format; a JPEG with an MP index (a camera's preview
    frame) is a JPEG, read at its first frame."""

    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            image = Image.open(BytesIO(data), formats=list(PHOTO_FORMATS))
        except (
            UnidentifiedImageError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
            OSError,
            ValueError,
            SyntaxError,
        ) as error:
            raise unsupported_file() from error
    image_format = "JPEG" if image.format == "MPO" else (image.format or "")
    if image_format not in PHOTO_FORMATS:
        image.close()
        raise unsupported_file()
    if image_format == "JPEG" and _jpeg_layout(data)[0] not in _DECODABLE_FRAMES:
        image.close()
        raise unsupported_file()
    return image, image_format


def _check_budget(image: Image.Image, image_format: str, data: bytes) -> None:
    """Refuse what would decode above the format's budget: before anything
    decodes (a PNG's EXIF may sit after its pixels) for a JPEG that buffers
    every coefficient at full size (progressive, or a first scan carrying
    fewer components than the frame), after ``draft`` for the rest."""

    limit = MAX_DECODED_PIXELS[image_format]
    first_scan = _jpeg_layout(data)[1] if image_format == "JPEG" else None
    whole = image_format == "JPEG" and (
        image.info.get("progressive") or first_scan is None or first_scan < image.layers
    )
    if whole and image.width * image.height > limit:
        raise unsupported_file()


def _orientation(image: Image.Image) -> int:
    return image.getexif().get(ExifTags.Base.Orientation, 1)


def _webp(image: Image.Image, quality: int) -> bytes:
    has_alpha = image.mode in {"RGBA", "LA", "PA"} or (
        image.mode == "P" and "transparency" in image.info
    )
    out = BytesIO()
    image.convert("RGBA" if has_alpha else "RGB").save(out, "WEBP", quality=quality, method=4)
    return out.getvalue()


def picture(data: bytes) -> Picture:
    """Decode an image at preview scale, turn it upright and make the viewer
    preview (1600 px) and the list thumbnail (480 px).

    No full-size copy is ever made: the image is reduced in place. Both
    variants are written without any metadata (no EXIF, no GPS); the original
    is kept byte for byte as uploaded. Its GPS position is read here, from
    the EXIF the decode has already parsed.
    """

    with _DECODE_SLOT:
        image, image_format = _open_image(data)
        try:
            content_type = PHOTO_FORMATS[image_format]
            width, height = image.size
            _check_budget(image, image_format, data)
            image.draft("RGB", (PREVIEW_EDGE, PREVIEW_EDGE))
            if image.width * image.height > MAX_DECODED_PIXELS[image_format]:
                raise unsupported_file()
            if _orientation(image) in {5, 6, 7, 8}:
                width, height = height, width
            where = location(image.getexif())
            image.thumbnail((PREVIEW_EDGE, PREVIEW_EDGE), Image.Resampling.LANCZOS)
            upright = ImageOps.exif_transpose(image)
            preview = _webp(upright, 82)
            upright.thumbnail((THUMBNAIL_EDGE, THUMBNAIL_EDGE), Image.Resampling.LANCZOS)
            thumbnail = _webp(upright, 80)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            raise unsupported_file() from error
        finally:
            image.close()
    return Picture(content_type, width, height, thumbnail, preview, where)


def location_columns(stored: Stored) -> dict[str, object]:
    """The media row's location columns for a decoded upload: its GPS
    position (none for a PDF, a text or a photo without one), read."""

    where = stored.picture.location if stored.picture else None
    return {
        "latitude": where.latitude if where else None,
        "longitude": where.longitude if where else None,
        "gps_read": True,
    }


def classify(data: bytes, kind: str) -> Stored:
    """The stored type of an upload of this media kind, from its bytes; an
    image is decoded (``picture``). Anything the kind does not take is 422."""

    accepted = KIND_TYPES[kind]
    if data.startswith(b"%PDF-"):
        if PDF_TYPE not in accepted:
            raise unsupported_file()
        return Stored(PDF_TYPE)
    try:
        probe, _format = _open_image(data)
    except Exception:
        probe = None
    if probe is not None:
        probe.close()
        made = picture(data)
        return Stored(made.content_type, made)
    if TEXT_TYPE in accepted and data and b"\x00" not in data:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = None
        # Markup (HTML, SVG, XML) is not a plain-text document.
        if text is not None and not text.lstrip("\ufeff \t\r\n").startswith("<"):
            return Stored(TEXT_TYPE)
    raise unsupported_file()


# EXIF orientation -> the stored-image point (x, y) of the upright point
# (u, v), for a stored image ``w`` x ``h`` (the inverse of exif_transpose).
_UPRIGHT_TO_STORED = {
    1: lambda u, v, w, h: (u, v),
    2: lambda u, v, w, h: (w - u, v),
    3: lambda u, v, w, h: (w - u, h - v),
    4: lambda u, v, w, h: (u, h - v),
    5: lambda u, v, w, h: (v, u),
    6: lambda u, v, w, h: (v, h - u),
    7: lambda u, v, w, h: (w - v, h - u),
    8: lambda u, v, w, h: (w - v, u),
}


def _portrait_reduction(pixels: int, side: float, image_format: str) -> int:
    """The JPEG scale (1, 2, 4 or 8) to decode a portrait at: the smallest
    that fits the format's budget, else the largest that still gives the
    crop 256 px. A small face in a 50-89 MP camera JPEG is decoded at half
    size and comes out a little softer instead of being refused."""

    budget = 1
    while budget < 8 and pixels / (budget * budget) > MAX_DECODED_PIXELS[image_format]:
        budget *= 2
    quality = 1
    while quality < 8 and side / (quality * 2) >= PORTRAIT_EDGE:
        quality *= 2
    return max(budget, quality)


def portrait(data: bytes, crop: Box) -> bytes:
    """A square portrait (256 px WebP, no metadata) from ``crop`` of the
    upright image, decoded at the smallest scale that still gives the crop
    256 px (within the same budget as ``picture``)."""

    with _DECODE_SLOT:
        image, image_format = _open_image(data)
        try:
            _check_budget(image, image_format, data)
            orientation = _orientation(image)
            stored_w, stored_h = image.size
            turned = orientation in {5, 6, 7, 8}
            upright_w = stored_h if turned else stored_w
            side = max(1.0, crop.w * upright_w)
            reduction = _portrait_reduction(stored_w * stored_h, side, image_format)
            if reduction > 1:
                image.draft(
                    "RGB", (math.ceil(stored_w / reduction), math.ceil(stored_h / reduction))
                )
            if image.width * image.height > MAX_DECODED_PIXELS[image_format]:
                raise unsupported_file()
            w, h = image.size
            uw, uh = (h, w) if turned else (w, h)
            box = (crop.x * uw, crop.y * uh, (crop.x + crop.w) * uw, (crop.y + crop.h) * uh)
            mapping = _UPRIGHT_TO_STORED.get(orientation, _UPRIGHT_TO_STORED[1])
            corners = [mapping(u, v, w, h) for u in (box[0], box[2]) for v in (box[1], box[3])]
            stored_box = (
                max(0, round(min(x for x, _ in corners))),
                max(0, round(min(y for _, y in corners))),
                min(w, round(max(x for x, _ in corners))),
                min(h, round(max(y for _, y in corners))),
            )
            if stored_box[2] <= stored_box[0] or stored_box[3] <= stored_box[1]:
                raise unsupported_file()
            piece = image.crop(stored_box)
            method = {
                2: Image.Transpose.FLIP_LEFT_RIGHT,
                3: Image.Transpose.ROTATE_180,
                4: Image.Transpose.FLIP_TOP_BOTTOM,
                5: Image.Transpose.TRANSPOSE,
                6: Image.Transpose.ROTATE_270,
                7: Image.Transpose.TRANSVERSE,
                8: Image.Transpose.ROTATE_90,
            }.get(orientation)
            if method is not None:
                piece = piece.transpose(method)
            square = piece.resize((PORTRAIT_EDGE, PORTRAIT_EDGE), Image.Resampling.LANCZOS)
            return _webp(square, 85)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            raise unsupported_file() from error
        finally:
            image.close()


def clean_name(raw: str | None, fallback: str) -> str:
    """The uploaded file's name as display metadata: its last path segment,
    no control characters or separators, at most 200 characters."""

    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    # One line, as a title is: a line break or tab is a space, a control goes.
    name = unicodedata.normalize("NFC", one_line(name)).strip()
    return name[:200] or fallback


def title_from_name(raw: str | None) -> str:
    """A title made from a file name: its clean name without the extension,
    one line as every title is; empty when nothing is left."""

    name = clean_name(raw, "")
    stem = name.rsplit(".", 1)[0] if "." in name else name
    return stem.strip()


def download_name(name: str, content_type: str) -> str:
    """``name`` with the extension its content type has, unless it has it already."""

    extension = EXTENSIONS.get(content_type, "")
    lower = name.lower()
    if not extension or lower.endswith(extension):
        return name
    if extension == ".jpg" and lower.endswith(".jpeg"):
        return name
    return f"{name}{extension}"
