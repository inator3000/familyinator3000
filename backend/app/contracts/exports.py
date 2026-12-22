"""Response schemas of the export."""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from inator_backend_kit import StrictResponseModel
from pydantic import Field


class LeftOutReason(StrEnum):
    # Its location, or data that may hold one, is where nothing can be changed safely: a
    # comment, a signed block, data after the picture.
    FIXED = "fixed"
    # Its metadata does not read as the format says, so a location cannot be ruled out.
    UNREADABLE = "unreadable"


class LeftOutPhotoOut(StrictResponseModel):
    id: UUID
    title: str
    file_name: str
    content_type: str
    thumbnail_url: str | None
    preview_url: str | None
    file_url: str
    reason: LeftOutReason


class PhotosLeftOutOut(StrictResponseModel):
    """The photos of one page of the check that an export without locations leaves out."""

    photos: list[LeftOutPhotoOut]
    checked: int = Field(description="Photos this page looked at")
    total: int = Field(description="Photos of the archive")
    next: UUID | None = Field(description="Ask again with ``after`` set to it; none at the end")


__all__ = ["LeftOutPhotoOut", "LeftOutReason", "PhotosLeftOutOut"]
