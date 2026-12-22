"""What an uploaded file really is, judged by its bytes; image thumbnails,
viewer previews and portrait squares.

The client's ``Content-Type`` and file name are never trusted: an image is
whatever backend-kit's ``PhotoDecoder`` decodes, a PDF is a PDF by its
signature, a text document UTF-8 without NUL bytes that is not markup.
Everything else (HTML, SVG, archives, executables) is refused, so nothing the
server hands back can run in a browser. Which of these a media kind accepts:
a photo is an image, a scan an image or a PDF, a document any of the three.

The decoding itself (one at a time, a per-format pixel budget against the
container's 1 GiB, preview-scale decoding, the refused JPEG frames) is the
kit's; this module holds the archive's sizes and what each kind takes.
"""

from __future__ import annotations

from dataclasses import dataclass

from inator_backend_kit import photos
from inator_backend_kit.photos import PDF_TYPE, PHOTO_TYPES, TEXT_TYPE, VARIANT_TYPE, sha256
from inator_backend_kit.photos import Crop as Box

from app.application.errors import unsupported_file
from app.application.media.gps import Location, location
from app.domain.text import one_line
from app.ports.files import Variant

THUMBNAIL_EDGE = 480
PREVIEW_EDGE = 1600
PORTRAIT_EDGE = 256
DECODER = photos.PhotoDecoder(
    refuse=unsupported_file,
    thumbnail_edge=THUMBNAIL_EDGE,
    preview_edge=PREVIEW_EDGE,
    portrait_edge=PORTRAIT_EDGE,
)
# The most pixels an image is decoded at, per format (the kit's budget, read
# at every decode).
MAX_DECODED_PIXELS = DECODER.max_decoded_pixels
IMAGE_TYPES = PHOTO_TYPES
# Which stored types each media kind accepts.
KIND_TYPES = {
    "photo": IMAGE_TYPES,
    "scan": IMAGE_TYPES | {PDF_TYPE},
    "document": IMAGE_TYPES | {PDF_TYPE, TEXT_TYPE},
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


def picture(data: bytes) -> Picture:
    """Decode an image at preview scale, turn it upright and make the viewer
    preview (1600 px) and the list thumbnail (480 px).

    Both variants are written without any metadata (no EXIF, no GPS); the
    original is kept byte for byte as uploaded. Its GPS position is read
    from the EXIF the decode has already parsed.
    """

    made = DECODER.decode(data, read_exif=location)
    assert made.preview is not None  # DECODER has a preview edge
    return Picture(
        made.content_type, made.width, made.height, made.thumbnail, made.preview, made.exif
    )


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
    if photos.is_pdf(data):
        if PDF_TYPE not in accepted:
            raise unsupported_file()
        return Stored(PDF_TYPE)
    if DECODER.photo_type(data) is not None:
        made = picture(data)
        return Stored(made.content_type, made)
    if TEXT_TYPE in accepted and photos.is_plain_text(data):
        return Stored(TEXT_TYPE)
    raise unsupported_file()


def variants(data: bytes, stored: Stored) -> dict[Variant, bytes]:
    """The files stored for a media item: the original and, of an image, its small copies."""

    out = {Variant.ORIGINAL: data}
    if stored.picture is not None:
        out[Variant.THUMBNAIL] = stored.picture.thumbnail
        out[Variant.PREVIEW] = stored.picture.preview
    return out


def portrait(data: bytes, crop: Box) -> bytes:
    """A square portrait (256 px WebP, no metadata) from ``crop`` of the
    upright image, decoded at the smallest scale that still gives the crop
    256 px (within the same budget as ``picture``)."""

    return DECODER.portrait(data, crop)


def clean_name(raw: str | None, fallback: str) -> str:
    """The uploaded file's name as display metadata: its last path segment,
    one line as a title is (a line break or tab is a space, a control goes),
    at most 200 characters."""

    return photos.clean_name(raw, fallback, tidy=one_line)


def title_from_name(raw: str | None) -> str:
    """A title made from a file name: its clean name without the extension,
    one line as every title is; empty when nothing is left."""

    name = clean_name(raw, "")
    stem = name.rsplit(".", 1)[0] if "." in name else name
    return stem.strip()


download_name = photos.download_name

__all__ = [
    "DECODER",
    "IMAGE_TYPES",
    "KIND_TYPES",
    "MAX_DECODED_PIXELS",
    "PDF_TYPE",
    "TEXT_TYPE",
    "VARIANT_TYPE",
    "Box",
    "Picture",
    "Stored",
    "classify",
    "clean_name",
    "download_name",
    "location_columns",
    "picture",
    "portrait",
    "sha256",
    "title_from_name",
]
