"""The whole file: the header, every record in order, the media nobody points to."""

from __future__ import annotations

from app.domain.gedcom.lines import Node, Parsed
from app.domain.gedcom.mapping.events import EventMapper
from app.domain.gedcom.mapping.families import FamilyMapper, _link_both_ways
from app.domain.gedcom.mapping.media import MediaMapper
from app.domain.gedcom.mapping.people import PeopleMapper
from app.domain.gedcom.mapping.records import (
    _HANDLED_RECORDS,
    Archive,
    raw,
)
from app.domain.gedcom.mapping.sources import SourceMapper


class _Mapper(PeopleMapper, FamilyMapper, SourceMapper, MediaMapper, EventMapper):
    def read_header(self, node: Node) -> None:
        header = self.header
        gedc = node.first("GEDC")
        header.gedcom_version = gedc.text("VERS") if gedc is not None else None
        sour = node.first("SOUR")
        if sour is not None:
            header.program = sour.value
            header.program_name = sour.text("NAME")
            header.program_version = sour.text("VERS")
        header.char = node.text("CHAR")
        header.language = node.text("LANG")
        plac = node.first("PLAC")
        if plac is not None and plac.text("FORM"):
            header.place_form = [part.strip() for part in plac.text("FORM").split(",")]  # type: ignore[union-attr]

    def run(self, *, consume: bool = False) -> Archive:
        records = self.parsed.records
        head = next((record for record in records if record.tag == "HEAD"), None)
        if head is not None:
            self.read_header(head)
        else:
            self.report.warn("no_header")
        people, families, sources, repositories, others = [], [], [], [], []
        for record in records:
            # Pointers to these records need their tags only: their lines can go once read.
            done = consume and record.tag in ("INDI", "FAM", "SOUR", "REPO")
            tag = record.tag
            if tag == "INDI":
                people.append(self.person(record))
            elif tag == "FAM":
                families.append(self.family(record))
            elif tag == "SOUR":
                sources.append(self.source(record))
            elif tag == "REPO":
                repositories.append(self.repository(record))
            elif tag == "OBJE":
                # Mapped when first pointed to; one nobody points to still counts.
                continue
            elif tag in _HANDLED_RECORDS:
                continue
            else:
                others.append(raw(record))
                self.report.tags[tag] += 1
            if done:
                record.children = ()
        for record in records:
            if record.tag == "OBJE" and record.xref and record.xref not in self.media:
                items = self._media_from(record, record.xref)
                self.media[record.xref] = items[0] if items else None  # type: ignore[assignment]
                self.media_order.extend(items)
        _link_both_ways(people, families, self.report)
        return Archive(
            header=self.header,
            people=people,
            families=families,
            sources=sources,
            repositories=repositories,
            media=self.media_order,
            other_records=others,
            report=self.report,
        )


def map_archive(parsed: Parsed, *, consume: bool = False) -> Archive:
    """The file's records. ``consume`` takes them apart on the way, so the lines and what
    they become are not both in memory: ``parsed`` has no records afterwards."""

    archive = _Mapper(parsed).run(consume=consume)
    if consume:
        parsed.records = []
    return archive
