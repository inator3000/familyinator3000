"""Request and response schemas of media, their links and portraits.

GEDCOM: a media item is an OBJE record (FILE + FORM, TITL); a link is an
``OBJE @O@`` pointer under the INDI, FAM, SOUR or event it is shown with (a
person's region and a portrait's crop as GEDCOM 7 CROP or ``_CROP``, in
fractions of the upright image here, pixels via ``width`` / ``height``).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID

from inator_backend_kit import (
    StrictRequestModel,
    StrictResponseModel,
    bounded_string,
    normalize_optional_string,
)
from pydantic import BeforeValidator, Field, field_validator, model_validator

from app.contracts.dates import DateIn, DateOut
from app.contracts.place_refs import PlaceAtOut
from app.contracts.versions import RecordVersion, SeenVersion


class MediaKind(StrEnum):
    PHOTO = "photo"
    SCAN = "scan"
    DOCUMENT = "document"


class MediaSort(StrEnum):
    DATE = "date"
    RECENT = "recent"


class LinkTargetKind(StrEnum):
    PERSON = "person"
    EVENT = "event"
    SOURCE = "source"
    FAMILY = "family"


def _blank_to_none(value: object) -> object:
    return normalize_optional_string(value) if isinstance(value, str) else value


Title = Annotated[
    str, bounded_string(min_length=1, max_length=500, strip_whitespace=True, single_line=True)
]
Description = Annotated[
    Annotated[str, bounded_string(max_length=20_000)] | None, BeforeValidator(_blank_to_none)
]
Fraction = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]

# A rectangle may end a rounding error past the image's edge.
_EDGE = 1.000001


class BoxIn(StrictRequestModel):
    """A rectangle in fractions of the upright image: 0, 0 is its top left."""

    x: Fraction
    y: Fraction
    w: Annotated[float, Field(gt=0, le=1, allow_inf_nan=False)]
    h: Annotated[float, Field(gt=0, le=1, allow_inf_nan=False)]

    @model_validator(mode="after")
    def _inside(self) -> Self:
        if self.x + self.w > _EDGE or self.y + self.h > _EDGE:
            raise ValueError("the rectangle must lie inside the image")
        return self


class BoxOut(StrictResponseModel):
    x: float
    y: float
    w: float
    h: float


# -- media -----------------------------------------------------------------------


class MediaPatch(StrictRequestModel):
    """Only the fields sent change; ``date`` and ``place_id`` null clear them."""

    title: Title | None = None
    kind: MediaKind | None = Field(
        default=None, description="A text document cannot become a photo or a scan (422)"
    )
    description: Description = None
    date: DateIn | None = Field(default=None, description="Wedding, 1947; abt. 1953")
    place_id: UUID | None = Field(default=None, description="Where it was taken or made")
    seen_version: SeenVersion = None

    @field_validator("title", "kind")
    @classmethod
    def _required_fields_are_not_cleared(cls, value: object) -> object:
        if value is None:
            raise ValueError("cannot be null")
        return value


class LinkTargetOut(StrictResponseModel):
    kind: LinkTargetKind
    id: UUID
    label: str = Field(description="Mykola Kovalenko; Marriage · 1947; S1 · Metric book")
    detail: str | None = Field(description="An event's principals")


class MediaLinkOut(StrictResponseModel):
    id: UUID
    target: LinkTargetOut
    position: int = Field(description="Order among the target's media, from 0")
    region: BoxOut | None = Field(description="Where the person is on the photo")


class _MediaFields(StrictResponseModel):
    id: UUID
    kind: MediaKind
    title: str
    date: DateOut | None
    place: PlaceAtOut | None
    content_type: str
    width: int | None = Field(description="The upright image's width; null for a PDF or text")
    height: int | None
    thumbnail_url: str | None = Field(description="480 px WebP; null for a PDF or text")
    preview_url: str | None = Field(description="1600 px WebP for the viewer; null likewise")
    file_url: str = Field(description="The file exactly as uploaded")


class MediaSummaryOut(_MediaFields):
    """A tile of the gallery."""

    links: list[MediaLinkOut]
    created_at: datetime


class MediaOut(MediaSummaryOut):
    description: str | None
    file_name: str
    size_bytes: int
    uploaded_by: UUID | None
    portraits: list[UUID] = Field(description="People whose portrait is cut from it")
    updated_at: datetime
    version: RecordVersion


class MediaPageOut(StrictResponseModel):
    items: list[MediaSummaryOut]
    next_cursor: str | None
    has_more: bool
    total: int


class MediaUploadOut(StrictResponseModel):
    items: list[MediaOut] = Field(description="One per uploaded file, in the order sent")


class MediaDeletedOut(StrictResponseModel):
    ok: bool
    links: int = Field(description="Links removed with it")
    portraits: int = Field(description="Portraits cut from it, removed with it")


class MediaRefOut(_MediaFields):
    """A media item as its target shows it (a person's, event's, source's or
    family's media, in their order)."""

    link_id: UUID
    position: int
    region: BoxOut | None


# -- links -----------------------------------------------------------------------


class MediaLinkIn(StrictRequestModel):
    """Exactly one target; ``position`` defaults to the end of its media."""

    person_id: UUID | None = None
    event_id: UUID | None = None
    source_id: UUID | None = None
    family_id: UUID | None = None
    position: int | None = Field(default=None, ge=0, le=100_000)
    region: BoxIn | None = Field(default=None, description="A person's only")

    @model_validator(mode="after")
    def _one_target(self) -> Self:
        targets = [self.person_id, self.event_id, self.source_id, self.family_id]
        if sum(target is not None for target in targets) != 1:
            raise ValueError("send exactly one of person_id, event_id, source_id and family_id")
        if self.region is not None and self.person_id is None:
            raise ValueError("only a person's link has a region")
        return self


class MediaLinkPatch(StrictRequestModel):
    """``position`` moves it among the target's media; ``region`` null clears it."""

    position: int | None = Field(default=None, ge=0, le=100_000)
    region: BoxIn | None = None


# -- portraits -------------------------------------------------------------------


class PortraitIn(StrictRequestModel):
    media_id: UUID = Field(description="An image linked to the person")
    crop: BoxIn = Field(description="A square in pixels: w x width = h x height")


class PortraitOut(StrictResponseModel):
    person_id: UUID
    media_id: UUID
    crop: BoxOut
    portrait_url: str = Field(description="The rendered 256 px square (WebP)")


class PortraitDeletedOut(StrictResponseModel):
    ok: bool
