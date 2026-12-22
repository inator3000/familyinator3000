"""The one presenter of media, their links and portraits."""

from __future__ import annotations

from uuid import UUID

from app.application.archive import store
from app.application.archive.places import PlaceIndex
from app.application.archive.presenters import date_out
from app.application.media.decode import IMAGE_TYPES
from db.models import Media, MediaLink, Portrait

TARGET_COLUMNS = ("person_id", "event_id", "source_id", "family_id")


def target_of(link: MediaLink) -> tuple[str, UUID]:
    """The kind and id of the one target a link points at."""

    for column in TARGET_COLUMNS:
        value = getattr(link, column)
        if value is not None:
            return column.removesuffix("_id"), value
    raise AssertionError("a media link has exactly one target")


def is_image(media: Media) -> bool:
    return media.content_type in IMAGE_TYPES


def portrait_url(portrait: Portrait) -> str:
    # A new portrait is a new row: its url changes with it, so a cached
    # square is never shown for another crop.
    return f"/api/portraits/{portrait.id}"


def box_out(row: object, prefix: str) -> dict | None:
    x = getattr(row, f"{prefix}_x")
    if x is None:
        return None
    return {
        "x": x,
        "y": getattr(row, f"{prefix}_y"),
        "w": getattr(row, f"{prefix}_w"),
        "h": getattr(row, f"{prefix}_h"),
    }


def picture_urls(media: Media) -> dict[str, str | None]:
    image = is_image(media)
    base = f"/api/media/{media.id}"
    return {
        "thumbnail_url": f"{base}/thumbnail" if image else None,
        "preview_url": f"{base}/preview" if image else None,
        "file_url": f"{base}/file",
    }


def _fields(media: Media, places: PlaceIndex) -> dict:
    return {
        "id": media.id,
        "kind": media.kind,
        "title": media.title,
        "date": date_out(store.event_date(media)),  # type: ignore[arg-type]
        "place": places.of(media),  # type: ignore[arg-type]
        "content_type": media.content_type,
        "width": media.width,
        "height": media.height,
        **picture_urls(media),
    }


def link_out(link: MediaLink, labels: dict[tuple[str, UUID], tuple[str, str | None]]) -> dict:
    kind, target_id = target_of(link)
    label, detail = labels.get((kind, target_id), ("Unknown", None))
    return {
        "id": link.id,
        "target": {"kind": kind, "id": target_id, "label": label, "detail": detail},
        "position": link.position,
        "region": box_out(link, "region"),
    }


def _ordered(links: list[MediaLink]) -> list[MediaLink]:
    order = {"person": 0, "family": 1, "event": 2, "source": 3}
    return sorted(links, key=lambda link: (order[target_of(link)[0]], link.created_at, link.id))


def media_summary(media: Media, links: list[MediaLink], labels: dict, places: PlaceIndex) -> dict:
    return {
        **_fields(media, places),
        "links": [link_out(link, labels) for link in _ordered(links)],
        "created_at": media.created_at,
    }


def media_out(
    media: Media,
    links: list[MediaLink],
    labels: dict,
    places: PlaceIndex,
    portraits: list[Portrait],
) -> dict:
    return {
        **media_summary(media, links, labels, places),
        "description": media.description,
        "file_name": media.file_name,
        "size_bytes": media.size_bytes,
        "uploaded_by": media.created_by_id,
        "portraits": [portrait.person_id for portrait in portraits],
        "updated_at": media.updated_at,
        "version": media.version,
    }


def media_ref(media: Media, link: MediaLink, places: PlaceIndex) -> dict:
    return {
        **_fields(media, places),
        "link_id": link.id,
        "position": link.position,
        "region": box_out(link, "region"),
    }


def portrait_out(portrait: Portrait) -> dict:
    return {
        "person_id": portrait.person_id,
        "media_id": portrait.media_id,
        "crop": box_out(portrait, "crop"),
        "portrait_url": portrait_url(portrait),
    }
