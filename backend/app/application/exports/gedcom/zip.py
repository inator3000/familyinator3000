"""Media files: OBJE records, missing files, FILE values and the paths inside a GEDZIP."""

from __future__ import annotations

import posixpath
from urllib.parse import quote, unquote

from app.application.archive.store import event_date
from app.application.exports.gedcom.base import ExporterBase
from app.application.exports.gedcom.tables import (
    _DRIVE,
    _SCHEME,
    _URL_SAFE,
    FORM_TYPES,
    FORM_WORDS,
)
from app.application.imports.package import path_key
from app.application.media import decode
from app.domain import dates
from app.domain.gedcom.output import Line
from db.models import (
    Media,
    MissingMedia,
)


class MediaWriter(ExporterBase):
    """Media records."""

    def media_record(self, media: Media) -> Line:
        kept = self._kept("media", media.id)
        data = (kept.data or {}) if kept else {}
        line = Line("OBJE", xref=self.xref("media", media.id))
        path = self.media_paths.get(media.id) or data.get("path") or f"media/{media.file_name}"
        media_type = media.content_type.split(";")[0].strip()
        file_line = line.add("FILE", self._file_value(path))
        file_line.add(
            "FORM",
            media_type if self.v7 else (data.get("form") or FORM_WORDS.get(media_type, "")) or None,
        )
        file_line.put("TITL", media.title)
        self.notes(line, media.description, kept)
        line.add("_KIND", media.kind)
        value = _media_date(media)
        if value is not None:
            self.date(line, value, "_DATE")
        if media.place_id is not None:
            self.place(line, media.place_id, None, value.earliest if value else None, tag="_PLAC")
        self.keep(line, kept, "OBJE")
        return line

    def missing_record(self, item: MissingMedia) -> Line:
        line = Line("OBJE", xref=self.xref("missing", item.id))
        file_line = line.add("FILE", self._file_value(item.path))
        form = (
            item.form or posixpath.splitext(item.path.replace("\\", "/"))[1].lstrip(".")
        ).lower()
        if self.v7:
            media_type = form if "/" in form else FORM_TYPES.get(form, "application/octet-stream")
            file_line.add("FORM", media_type)
        else:
            file_line.put("FORM", FORM_WORDS.get(form, form) or None)
        file_line.put("TITL", item.title)
        data = item.data or {}
        kept = {"data": data, "import_id": item.import_id}
        self.notes(line, data.get("note"), kept)
        line.put("_KIND", data.get("kind"))
        if data.get("date"):
            try:
                self.date(line, dates.parse(data["date"]), "_DATE")
            except dates.DateError, ValueError:
                line.add("_DATE", data["date"])
        if data.get("place"):
            line.add("_PLAC", data["place"])
        self.keep(line, kept, "OBJE")
        return line

    def _file_value(self, path: str) -> str:
        if not self.v7:
            return path
        if _SCHEME.match(path):
            return path
        if _DRIVE.match(path) or path.startswith("\\\\"):
            return "file:///" + quote(path.replace("\\", "/").lstrip("/"), safe=_URL_SAFE)
        if path.startswith("/"):
            return "file://" + quote(path, safe=_URL_SAFE)
        # Already a URL (a 7.0 file's), or a relative path: only what a URL
        # cannot hold is escaped, so writing it again changes nothing.
        return quote(path.replace("\\", "/"), safe=_URL_SAFE)


def _media_date(media: Media) -> dates.GenealogicalDate | None:
    return event_date(media)  # type: ignore[arg-type]


def zip_name(media: Media, used: set[str]) -> str:
    """The file's path inside a GEDZIP: ``media/<its name>``, numbered when taken."""

    name = decode.clean_name(media.file_name, media.kind) or "file"
    # A literal escape could make the generated FILE itself match two names.
    if unquote(name) != name:
        name = name.replace("%", "_")
    stem, extension = posixpath.splitext(name)
    candidate = f"media/{name}"
    number = 1
    while path_key(candidate) in used:
        number += 1
        candidate = f"media/{stem}-{number}{extension}"
    used.add(path_key(candidate))
    return candidate
