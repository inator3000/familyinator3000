"""What a file and the GEDCOM lines about it become: the media item, its links with their
marked areas and kept lines, and the portraits.

The one place for both ways a file arrives: inside the import's ZIP (``writer``) and
uploaded later for an entry of the missing files (``attach``). An entry keeps everything
its record and links said (``missing_facts``, ``missing_link``), so ``record_of`` and
``ref_of`` read it back as the mapped file had it.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from inator_backend_kit.errors import ApplicationError

from app.application.media import decode
from app.domain import dates
from app.domain.dates import GenealogicalDate
from app.domain.dates import gedcom as gedcom_date
from app.domain.gedcom.mapping import MediaRec, MediaRef, PlaceRef, joined_lines

# A portrait needs at least this many pixels of the photo.
MIN_PORTRAIT = 16
TARGETS = ("person", "event", "source", "family")


def date_columns(value: GenealogicalDate | None) -> dict:
    start = value.start if value else None
    end = value.end if value else None
    return {
        "date_qualifier": value.qualifier if value else None,
        "date_calendar": value.calendar if value else None,
        "date_start_year": start.year if start else None,
        "date_start_month": start.month if start else None,
        "date_start_day": start.day if start else None,
        "date_end_year": end.year if end else None,
        "date_end_month": end.month if end else None,
        "date_end_day": end.day if end else None,
        "date_phrase": value.phrase if value else None,
        "date_earliest": value.earliest if value else None,
        "date_latest": value.latest if value else None,
        "date_sort_key": value.sort_key if value else None,
    }


# -- the file ----------------------------------------------------------------------


@dataclass(frozen=True)
class File:
    """A file read and decoded, ready to be stored."""

    name: str
    data: bytes
    stored: decode.Stored
    kind: str

    @property
    def size(self) -> tuple[int, int] | None:
        picture = self.stored.picture
        return (picture.width, picture.height) if picture is not None else None


def open_file(name: str, data: bytes, wanted: str | None, scan: bool) -> File:
    """The file as the kind its record gave it (``_KIND``), else as a photo, or a scan when
    only sources show it (``scan``); as a document when it is not one. Raises
    ``ApplicationError`` for a file the archive does not take."""

    kind = wanted or ("scan" if scan else "photo")
    try:
        stored = decode.classify(data, kind)
    except ApplicationError:
        if kind == "document":
            raise
        kind = "document"
        stored = decode.classify(data, kind)
    if stored.content_type in (decode.PDF_TYPE, decode.TEXT_TYPE) and kind != "document":
        kind = "scan" if scan and stored.content_type == decode.PDF_TYPE else "document"
    return File(name, data, stored, kind)


def title_of(name: str) -> str:
    """The title of a photo nobody named: its file's name."""

    return (decode.title_from_name(name) or "Photo")[:500]


def media_row(item: MediaRec, file: File, place_id: UUID | None) -> dict[str, Any]:
    """The media item's columns: the file's own and what its record said."""

    return {
        "kind": file.kind,
        "title": item.title[:500] if item.title else title_of(file.name),
        "description": item.note,
        "file_name": decode.clean_name(file.name, file.kind),
        "content_type": file.stored.content_type,
        "size_bytes": len(file.data),
        "sha256": decode.sha256(file.data),
        "width": file.size[0] if file.size else None,
        "height": file.size[1] if file.size else None,
        **decode.location_columns(file.stored),
        "place_id": place_id,
        **date_columns(item.date),
    }


def media_source(item: MediaRec) -> dict:
    """What the export needs of the record beside its kept lines."""

    return {"key": item.key, "path": item.path, "form": item.form}


# -- the links ----------------------------------------------------------------------


def _joined(first: MediaRef, other: MediaRef) -> MediaRef:
    return MediaRef(
        ext=joined_lines(first.ext, other.ext),
        orig={**other.orig, **first.orig},
        key=first.key,
        crop=first.crop if first.crop is not None else other.crop,
        primary=first.primary or other.primary,
        portrait=first.portrait or other.portrait,
    )


def one_per_target[KeyT](refs: Iterable[tuple[KeyT, MediaRef]]) -> dict[KeyT, MediaRef]:
    """The links by key (what is shown where): two lines saying the same link are one,
    with the kept lines, the area and the main-photo mark of both."""

    found: dict[KeyT, MediaRef] = {}
    for key, ref in refs:
        found[key] = _joined(found[key], ref) if key in found else ref
    return found


def region(ref: MediaRef, target: str, size: tuple[int, int] | None) -> dict[str, float]:
    """A person's marked area, in fractions of the photo; none that lies outside it."""

    if target != "person" or ref.crop is None or size is None:
        return {}
    top, left, height, width = ref.crop
    image_w, image_h = size
    x, y = left / image_w, top / image_h
    w, h = min(width / image_w, 1 - x), min(height / image_h, 1 - y)
    if not (0 <= x < 1 and 0 <= y < 1 and w > 0 and h > 0):
        return {}
    return {"region_x": x, "region_y": y, "region_w": w, "region_h": h}


def link_row(
    ref: MediaRef,
    media_id: UUID,
    target: str,
    target_id: UUID,
    position: int,
    size: tuple[int, int] | None,
) -> dict[str, Any]:
    area = dict.fromkeys(("region_x", "region_y", "region_w", "region_h"))
    return {
        "media_id": media_id,
        **{f"{kind}_id": target_id if kind == target else None for kind in TARGETS},
        "position": position,
        **area,
        **region(ref, target, size),
    }


# -- the portrait ------------------------------------------------------------------


def _portrait_box(crop: tuple | None, size: tuple[int, int]) -> decode.Box:
    width, height = size
    if crop is not None:
        top, left, crop_h, crop_w = crop
        side = max(crop_w, crop_h)
        cx, cy = left + crop_w / 2, top + crop_h / 2
    else:
        side = min(width, height)
        cx, cy = width / 2, height / 3 if height > width else height / 2
    side = min(side, width, height)
    x = min(max(cx - side / 2, 0), width - side)
    y = min(max(cy - side / 2, 0), height - side)
    return decode.Box(x / width, y / height, side / width, side / height)


def portrait(data: bytes, ref: MediaRef, size: tuple[int, int]) -> tuple[decode.Box, bytes] | None:
    """The square cut for a person whose main photo this is: as chosen, else around
    the marked area, else
    the middle of the photo. ``None`` when the area is too small. Raises what decoding does."""

    if ref.portrait:
        chosen = decode.Box(*ref.portrait)
        across, down = chosen.w * size[0], chosen.h * size[1]
        if min(across, down) >= MIN_PORTRAIT and math.isclose(
            across, down, rel_tol=0.01, abs_tol=2.0
        ):
            return chosen, decode.portrait(data, chosen)
    box = _portrait_box(ref.crop, size)
    if box.w * size[0] < MIN_PORTRAIT:
        return None
    return box, decode.portrait(data, box)


def portrait_row(person_id: UUID, media_id: UUID, link_id: UUID, box: decode.Box) -> dict:
    return {
        "person_id": person_id,
        "media_id": media_id,
        "link_id": link_id,
        "crop_x": box.x,
        "crop_y": box.y,
        "crop_w": box.w,
        "crop_h": box.h,
    }


# -- an entry of the missing files -------------------------------------------------


def missing_facts(item: MediaRec) -> dict:
    """What a missing file's record said besides its path, title and form."""

    facts: dict = {"key": item.key, "xref": item.xref, **(item.data() or {})}
    if item.note:
        facts["note"] = item.note
    if item.kind:
        facts["kind"] = item.kind
    if item.date is not None:
        facts["date"] = gedcom_date(item.date)
    if item.place is not None:
        facts["place"] = item.place.text
        if item.place.form:
            facts["place_form"] = item.place.form
        if item.place.latitude is not None:
            facts["place_at"] = [item.place.latitude, item.place.longitude]
    return facts


def missing_link(ref: MediaRef, target: str, target_id: UUID) -> dict:
    link: dict = {"target": target, "id": str(target_id)}
    if ref.crop is not None:
        link["crop"] = list(ref.crop)
    if ref.primary:
        link["primary"] = True
        if ref.portrait:
            link["portrait"] = list(ref.portrait)
    if ref.ext or ref.orig:
        link["data"] = ref.data()
    return link


def _date(text: str | None) -> GenealogicalDate | None:
    if not text:
        return None
    try:
        return dates.parse(text)
    except dates.DateError, ValueError:
        return None


def _place(facts: dict) -> PlaceRef | None:
    text = facts.get("place")
    parts = [part.strip() for part in (text or "").split(",") if part.strip()]
    if not text or not parts:
        return None
    latitude, longitude = facts.get("place_at") or (None, None)
    return PlaceRef(text, parts[:16], facts.get("place_form"), latitude, longitude)


def record_of(path: str, title: str | None, form: str | None, facts: dict | None) -> MediaRec:
    """The record of a missing file, as ``missing_facts`` kept it."""

    facts = facts or {}
    kind = facts.get("kind")
    return MediaRec(
        ext=facts.get("ext") or [],
        orig=facts.get("orig") or {},
        key=facts.get("key") or "",
        xref=facts.get("xref") or None,
        path=path,
        form=form,
        title=title,
        note=facts.get("note"),
        kind=kind if kind in decode.KIND_TYPES else None,
        date=_date(facts.get("date")),
        place=_place(facts),
    )


def ref_of(link: dict) -> MediaRef:
    """The link of a missing file, as ``missing_link`` kept it."""

    kept = link.get("data") or {}
    crop = link.get("crop")
    return MediaRef(
        ext=kept.get("ext") or [],
        orig=kept.get("orig") or {},
        crop=tuple(crop) if crop else None,
        primary=bool(link.get("primary")),
        portrait=tuple(link["portrait"]) if link.get("portrait") else None,
    )


__all__ = [
    "TARGETS",
    "File",
    "date_columns",
    "link_row",
    "media_row",
    "media_source",
    "missing_facts",
    "missing_link",
    "one_per_target",
    "open_file",
    "portrait",
    "portrait_row",
    "record_of",
    "ref_of",
    "title_of",
]
