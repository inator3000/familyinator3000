"""What every part of the mapping shares: the index of records, the report, small values
(cut, joined, notes), dates and places."""

from __future__ import annotations

import re
import unicodedata

from app.domain import dates
from app.domain.gedcom.lines import GedcomError, Node, Parsed, is_v7
from app.domain.gedcom.mapping.records import (
    _LAT,
    _LON,
    MAX_MAPPED_TEXT,
    NOTE,
    SHORT_TEXT,
    Header,
    Kept,
    MediaRec,
    PlaceRef,
    Raw,
    Report,
    raw,
)
from app.domain.text import one_line

# -- helpers ---------------------------------------------------------------------


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text)


DATE_PHRASES = ("PHRASE", "_PHRASE")


def date_phrase(node: Node) -> Node | None:
    """The words of a DATE: ``PHRASE`` in 7.0, ``_PHRASE`` in a 5.5.1 file
    (which has no PHRASE of its own)."""
    return node.first("PHRASE") or node.first("_PHRASE")


def phrase_of(node: Node) -> str | None:
    """The words beside a ROLE, a PEDI or a name TYPE: ``PHRASE`` in 7.0, ``_PHRASE`` in a 5.5.1 file."""

    return (node.text("PHRASE") or node.text("_PHRASE") or "").strip() or None


# Standard tags kept without a warning: identifiers and change records.
_QUIET_STANDARD = {
    "RIN", "RFN", "AFN", "REFN", "UID", "EXID", "CHAN", "CREA", "RESN", "LANG",
    "ADDR", "AGE", "AGNC", "PHON", "EMAIL", "FAX", "WWW", "SUBM", "ANCI", "DESI",
    "HUSB", "WIFE", "TYPE", "PHRASE", "RELI",
}  # fmt: skip


def _coordinate(text: str | None, pattern: re.Pattern[str], negative: str, bound: float):
    if not text:
        return None
    match = pattern.match(text.strip())
    if match is None:
        return None
    value = float(match.group(2).replace(",", "."))
    hemisphere = (match.group(1) or match.group(3) or "").upper()
    if hemisphere == negative:
        value = -abs(value)
    if not -bound <= value <= bound:
        return None
    return value


def _raw_size(item: Raw) -> int:
    size, pending = 0, [item]
    while pending:
        line = pending.pop()
        size += len(line["t"]) + len(line.get("v") or "") + 8
        pending.extend(line.get("c", ()))
    return size


class MapperBase:
    def __init__(self, parsed: Parsed) -> None:
        self.parsed = parsed
        self.v7 = is_v7(parsed.version)
        self.report = Report()
        self.index: dict[str, Node] = {}
        for record in parsed.records:
            if record.xref is not None:
                if record.xref in self.index:
                    self.report.warn("duplicate_xref", record.xref)
                    continue
                self.index[record.xref] = record
        self.media: dict[str, MediaRec] = {}
        self.media_order: list[MediaRec] = []
        self.header = Header()
        self._inline_media = 0
        self._media_refs = 0
        self._text = 0
        # A shared note's own lines and their size, by its xref.
        self._note_lines: dict[str | None, tuple[list[Raw], int]] = {}

    # -- small values --------------------------------------------------------

    def cut(self, text: str | None, limit: int, what: str) -> str | None:
        if text is None:
            return None
        text = text.strip()
        if not text:
            return None
        if len(text) > limit:
            self.report.warn("value_cut", f"{what}: {text[:40]}…")
            text = text[:limit].rstrip()
        self._text += len(text)
        if self._text > MAX_MAPPED_TEXT:
            raise GedcomError("too_much_text", "The file holds more text than allowed")
        return text

    def joined(self, text: str, what: str) -> str:
        """``text`` as one line; a value that was not is counted."""

        single = one_line(text)
        if single != text:
            self.report.warn("line_joined", f"{what}: {single.strip()[:40]}")
        return single

    def line(self, text: str | None, limit: int, what: str) -> str | None:
        """A one-line value (a name, a title, a locator), cut to ``limit``."""

        return None if text is None else self.cut(self.joined(text, what), limit, what)

    def keep(self, target: Kept, node: Node, where: str) -> None:
        """Keep a line the archive has no column for."""

        target.ext.append(raw(node))
        self.report.tags[node.tag] += 1
        if not node.tag.startswith("_") and node.tag not in _QUIET_STANDARD:
            self.report.warn("unknown_tag", f"{where}: {node.tag}")

    def note_text(self, node: Node) -> str | None:
        """A NOTE / SNOTE line's text: its own, or the record it points to."""

        pointer = node.pointer
        if pointer is None:
            return node.value
        record = self.index.get(pointer)
        if record is None or record.tag not in ("NOTE", "SNOTE"):
            self.report.warn("broken_pointer", f"NOTE {pointer}")
            return None
        return record.value

    def keep_note_lines(self, target: Kept, nodes: list[Node]) -> None:
        """What stands under the notes besides their text (sources, translations, ids; a
        shared note's own lines too): kept with the note and written back under it. Every
        record that points to a shared note gets a copy of its lines, as of its text: the
        copies count against the file's text budget."""

        kept: list[Raw] = []
        shared: set[str] = set()
        for node in nodes:
            for line in node.children:
                self.report.tags[line.tag] += 1
                kept.append(raw(line))
            pointer = node.pointer
            record = self.index.get(pointer) if pointer is not None else None
            if record is None or record.tag not in ("NOTE", "SNOTE") or pointer in shared:
                continue
            shared.add(pointer)
            lines, size = self._shared_note_lines(record)
            self._text += size
            if self._text > MAX_MAPPED_TEXT:
                raise GedcomError("too_much_text", "The file holds more text than allowed")
            kept += lines
        if kept:
            target.orig["note_ext"] = kept

    def _shared_note_lines(self, record: Node) -> tuple[list[Raw], int]:
        found = self._note_lines.get(record.xref)
        if found is None:
            lines = [raw(line) for line in record.children]
            for line in record.children:
                self.report.tags[line.tag] += 1
            found = lines, sum(_raw_size(line) for line in lines)
            self._note_lines[record.xref] = found
        return found

    def notes(self, nodes: list[Node], limit: int = NOTE) -> str | None:
        """The notes' texts joined, up to a little over ``limit`` characters
        (the caller cuts to it)."""

        texts: list[str] = []
        size = 0
        for node in nodes:
            text = self.note_text(node)
            if not text:
                continue
            texts.append(text[: limit + 1])
            size += len(texts[-1]) + 2
            if size > limit:
                break
        return "\n\n".join(texts) if texts else None

    def date(
        self, node: Node | None, where: str
    ) -> tuple[dates.GenealogicalDate | None, str | None]:
        if node is None:
            return None, None
        phrase_node = date_phrase(node)
        if node.value is None:
            # 7.0: a date known only as words is an empty DATE with a PHRASE.
            phrase = self.cut(phrase_node.value, SHORT_TEXT, "date phrase") if phrase_node else None
            return (dates.GenealogicalDate(phrase=phrase), None) if phrase else (None, None)
        text = node.value.strip()
        try:
            value = dates.parse(text)
            # A PHRASE line holds the words (all of them, where the export
            # had to shorten the ones in a long 5.5.1 DATE).
            if phrase_node is not None and phrase_node.value:
                value = dates.GenealogicalDate(
                    value.qualifier, value.start, value.end, value.calendar,
                    self.cut(phrase_node.value, SHORT_TEXT, "date phrase"),
                )  # fmt: skip
        except dates.DateError, ValueError, OverflowError:
            phrase = self.cut(text, SHORT_TEXT, "date") or text[:SHORT_TEXT]
            value = self._local_date(text, phrase, where)
        return value, text

    def _local_date(self, text: str, phrase: str, where: str) -> dates.GenealogicalDate:
        """Not a GEDCOM date: one the date field reads (``07.07.2012``, ``07.2012``,
        ``2012-07-07``, ``7 липня 2012 р.``) is that date, the words as written its
        phrase; anything else is the phrase alone."""

        try:
            # More than this before any words in parentheses is no date anyone wrote, and
            # reading typed dates is made for a form's short field.
            if len(text.partition("(")[0]) > SHORT_TEXT:
                raise dates.DateError("Not a date")
            read = dates.read(text)
            dates.validate(read)
        except dates.DateError, ValueError, OverflowError:
            self.report.warn("date_as_phrase", f"{where}: {text}")
            return dates.GenealogicalDate(phrase=phrase)
        if read.start is None:
            self.report.warn("date_as_phrase", f"{where}: {text}")
            return dates.GenealogicalDate(phrase=phrase)
        self.report.warn("date_local_form", f"{where}: {text} → {dates.display(read)}")
        return dates.GenealogicalDate(read.qualifier, read.start, read.end, read.calendar, phrase)

    def place(self, node: Node | None) -> PlaceRef | None:
        if node is None or not node.value:
            return None
        text = self.joined(node.value, "place").strip()[:SHORT_TEXT]
        parts = [part.strip() for part in text.split(",")]
        parts = [part[:SHORT_TEXT] for part in parts if part][:16]
        form_text = node.text("FORM")
        form = (
            [part.strip() for part in form_text.split(",")] if form_text else self.header.place_form
        )
        ref = PlaceRef(text=text, parts=parts, form=form)
        map_node = node.first("MAP")
        if map_node is not None:
            latitude = _coordinate(map_node.text("LATI"), _LAT, "S", 90)
            longitude = _coordinate(map_node.text("LONG"), _LON, "W", 180)
            if latitude is not None and longitude is not None:
                ref.latitude, ref.longitude = latitude, longitude
            else:
                self.report.warn("bad_coordinates", text)
        return ref

    def place_ext(self, target: Kept, node: Node | None) -> None:
        """The PLAC's lines beyond FORM and MAP stay on the event."""

        if node is None:
            return
        extra = [child for child in node.children if child.tag not in ("FORM", "MAP")]
        map_node = node.first("MAP")
        if extra or (map_node is not None and any(
            child.tag not in ("LATI", "LONG") for child in map_node.children
        )):  # fmt: skip
            target.orig["plac"] = self._notes_inline(node, raw(node))

    def _notes_inline(self, node: Node, kept: Raw) -> Raw:
        """``kept`` (``raw(node)``) with each NOTE / SNOTE pointing to a shared note written as
        that note's text: the shared note records are not kept (``records._HANDLED_RECORDS``),
        so the pointer could not be written back (audit 2 B-P2-4). As a shared note copied onto
        a record: each copy cut to ``NOTE`` and counted against the file's text budget
        (``cut``), and one copy per place however often its lines point to it."""

        seen: set[str] = set()

        def inline(item: Node, out: Raw) -> None:
            children = []
            for child, child_out in zip(item.children, out.get("c", []), strict=True):
                if child.tag in ("NOTE", "SNOTE") and child.pointer is not None:
                    if child.pointer in seen:
                        continue
                    seen.add(child.pointer)
                    text = self.cut(self.note_text(child), NOTE, "Place note")
                    if text:
                        child_out = {"t": "NOTE", "v": text}
                else:
                    inline(child, child_out)
                children.append(child_out)
            if "c" in out:
                out["c"] = children

        inline(node, kept)
        return kept
