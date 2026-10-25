"""The whole file: the header, every record in order, the text."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from app.application.exports.gedcom.base import ExporterBase
from app.application.exports.gedcom.events import EventWriter
from app.application.exports.gedcom.names import NameWriter
from app.application.exports.gedcom.records import RecordWriter
from app.application.exports.gedcom.snapshot import Snapshot
from app.application.exports.gedcom.tables import (
    EXTENSION_TAGS,
    EXTENSION_URI,
    PRODUCT,
    PRODUCT_NAME,
    PRODUCT_VERSION,
)
from app.application.exports.gedcom.xrefs import _natural
from app.application.exports.gedcom.zip import MediaWriter
from app.domain import dates
from app.domain.gedcom.output import Line, lines


@dataclass
class Exporter(RecordWriter, NameWriter, EventWriter, MediaWriter, ExporterBase):
    snapshot: Snapshot
    version: str
    # GEDZIP: each stored file's path inside the archive.
    with_media: bool = False
    now: datetime = field(default_factory=lambda: datetime.now(UTC))
    media_paths: dict[UUID, str] = field(default_factory=dict)

    # -- the file ---------------------------------------------------------------------------------

    def header(self) -> Line:
        head = Line("HEAD")
        if self.v7:
            head.add("GEDC").add("VERS", "7.0")
            schema = head.add("SCHMA")
            for tag in EXTENSION_TAGS:
                schema.add("TAG", f"{tag} {EXTENSION_URI}{tag.lower()}")
        source = head.add("SOUR", PRODUCT)
        source.add("VERS", PRODUCT_VERSION)
        source.add("NAME", PRODUCT_NAME)
        day = head.add("DATE", f"{self.now.day} {dates.MONTHS[self.now.month - 1]} {self.now.year}")
        day.add("TIME", self.now.strftime("%H:%M:%S"))
        if not self.v7:
            head.add("SUBM", self.submitter, verbatim=True)
            gedc = head.add("GEDC")
            gedc.add("VERS", "5.5.1")
            gedc.add("FORM", "LINEAGE-LINKED")
            head.add("CHAR", "UTF-8")
        return head

    def records(self) -> Iterator[Line]:
        snap = self.snapshot
        self.media_by_id = {media.id: media for media in snap.media}
        others = [line for row in snap.records if (line := self.other(row)) is not None]
        submitters = [line for line in others if line.tag == "SUBM"]
        self.submitter = submitters[0].xref if submitters else None
        generated = None
        if not self.v7 and self.submitter is None:
            self.submitter = self._fresh_submitter()
            generated = Line("SUBM", xref=self.submitter)
            generated.add("NAME", PRODUCT_NAME)
        yield self.header()
        if generated is not None:
            yield generated
        yield from submitters
        for kind, rows, build in (
            ("person", snap.people, self.person),
            ("family", snap.families, self.family),
            ("source", snap.sources, self.source),
            ("repository", snap.repositories, self.repository),
            ("media", snap.media, self.media_record),
        ):
            for row in sorted(rows, key=lambda row, kind=kind: _natural(self.xref(kind, row.id))):
                yield build(row)
        for item in sorted(snap.missing, key=lambda item: _natural(self.xref("missing", item.id))):
            yield self.missing_record(item)
        yield from (line for line in others if line.tag != "SUBM")
        yield Line("TRLR")

    def _fresh_submitter(self) -> str:
        number = 1
        while f"@U{number}@" in self.xrefs.used:
            number += 1
        self.xrefs.used.add(f"@U{number}@")
        return f"@U{number}@"

    def text_lines(self) -> Iterator[str]:
        for record in self.records():
            yield from lines([record], v7=self.v7)
