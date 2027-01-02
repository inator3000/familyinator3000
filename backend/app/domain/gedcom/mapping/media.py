"""OBJE records and the media links that point to them (files, regions)."""

from __future__ import annotations

from app.domain.gedcom.lines import Node
from app.domain.gedcom.mapping.base import MapperBase
from app.domain.gedcom.mapping.records import (
    FILE_PATH,
    MAX_FILES,
    MAX_MEDIA_REFS,
    MAX_MEDIA_REFS_TOTAL,
    MEDIA_KINDS,
    NOTE,
    SHORT_TEXT,
    MediaRec,
    MediaRef,
)


class MediaMapper(MapperBase):
    """Media items and the links to them."""

    def _media_from(self, node: Node, xref: str | None) -> list[MediaRec]:
        found = []
        title = node.text("TITL")
        form = node.text("FORM")
        note_nodes = node.all("NOTE") + node.all("SNOTE")
        note = self.notes(note_nodes)
        files = node.all("FILE")
        if len(files) > MAX_FILES:
            self.report.warn("too_many_files", xref or "inline OBJE")
            files = files[:MAX_FILES]
        kind = (node.text("_KIND") or "").strip().lower()
        kind = kind if kind in MEDIA_KINDS else None
        media_date, _text = self.date(node.first("_DATE"), xref or "OBJE")
        media_place = self.place(node.first("_PLAC"))
        # A reference's own lines (crop, primary) are read by ``media_ref``.
        mapped = ("FILE", "TITL", "FORM", "NOTE", "SNOTE", "_DATE", "_PLAC")
        if kind is not None:
            mapped += ("_KIND",)
        if xref is None:
            mapped += ("_PRIM", "_PRIMARY", "_POSITION", "CROP", "_CROP")
        rest = [c for c in node.children if c.tag not in mapped]
        for index, file_node in enumerate(files):
            path = (file_node.value or "").strip()
            if not path:
                self.report.warn("media_without_file", xref or "inline OBJE")
                continue
            item = MediaRec(
                key=f"{xref or 'inline'}#{index}" if xref else f"inline:{self._inline_media}",
                xref=xref if index == 0 else None,
                path=path[:FILE_PATH],
                form=file_node.text("FORM") or form,
                title=self.line(file_node.text("TITL") or title, SHORT_TEXT, "media title"),
                note=self.cut(note, NOTE, "media note") if index == 0 else None,
                kind=kind,
                date=media_date if index == 0 else None,
                place=media_place if index == 0 else None,
            )
            self._inline_media += 0 if xref else 1
            form_node = file_node.first("FORM")
            extra = [c for c in file_node.children if c.tag not in ("FORM", "TITL")]
            if form_node is not None:
                extra += [c for c in form_node.children]
            for child in extra:
                self.keep(item, child, "OBJE FILE")
            if index == 0:
                self.keep_note_lines(item, note_nodes)
                for child in rest:
                    self.keep(item, child, "OBJE")
            found.append(item)
        if not files:
            self.report.warn("media_without_file", xref or "inline OBJE")
        return found

    def media_ref(self, node: Node, where: str) -> list[MediaRef]:
        pointer = node.pointer
        if pointer is not None:
            if pointer not in self.media:
                record = self.index.get(pointer)
                if record is None or record.tag != "OBJE":
                    self.report.warn("broken_pointer", f"{where}: OBJE {pointer}")
                    return []
                items = self._media_from(record, pointer)
                self.media[pointer] = items[0] if items else None  # type: ignore[assignment]
                self.media_order.extend(items)
                # Further FILEs of the record are linked like the first.
                self.media[pointer + "+"] = items[1:]  # type: ignore[assignment]
            first = self.media.get(pointer)
            if first is None:
                return []
            items = [first, *self.media.get(pointer + "+", [])]  # type: ignore[list-item]
            refs = []
            for item in items:
                ref = MediaRef(key=item.key)
                self._ref_details(ref, node, where)
                refs.append(ref)
            return refs
        items = self._media_from(node, None)
        self.media_order.extend(items)
        refs = []
        for item in items:
            ref = MediaRef(key=item.key)
            for child in node.children:
                if child.tag in ("_PRIM", "_PRIMARY") and (child.value or "").upper().startswith(
                    "Y"
                ):
                    ref.primary = True
                elif child.tag == "_POSITION":
                    ref.crop = _position(child.value)
            refs.append(ref)
        return refs

    def _ref_details(self, ref: MediaRef, node: Node, where: str) -> None:
        for child in node.children:
            if child.tag in ("CROP", "_CROP"):
                values = {part.tag: _number(part.value) for part in child.children}
                if all(values.get(key) is not None for key in ("TOP", "LEFT", "HEIGHT", "WIDTH")):
                    ref.crop = (values["TOP"], values["LEFT"], values["HEIGHT"], values["WIDTH"])  # type: ignore[assignment]
                else:
                    self.keep(ref, child, where)
            elif child.tag == "_FAM_CROP":
                ref.portrait = _portrait(child.value)
                if ref.portrait is None:
                    self.keep(ref, child, where)
            elif child.tag in ("_PRIM", "_PRIMARY"):
                ref.primary = (child.value or "").upper().startswith("Y")
                ref.orig["prim"] = child.tag
            elif child.tag == "_POSITION":
                ref.crop = _position(child.value)
                if ref.crop is None:
                    self.keep(ref, child, where)
            elif child.tag == "TITL":
                ref.orig["titl"] = child.value
            else:
                self.keep(ref, child, where)

    def media_refs(self, nodes: list[Node], where: str) -> list[MediaRef]:
        refs: list[MediaRef] = []
        for node in nodes:
            if len(refs) >= MAX_MEDIA_REFS or self._media_refs >= MAX_MEDIA_REFS_TOTAL:
                self.report.warn("too_many_media_links", where)
                break
            found = self.media_ref(node, where)[: MAX_MEDIA_REFS - len(refs)]
            self._media_refs += len(found)
            refs.extend(found)
        return refs


def _number(text: str | None) -> float | None:
    if text is None:
        return None
    try:
        value = float(text.strip())
    except ValueError:
        return None
    return value if value >= 0 and value < 1e9 else None


def _portrait(text: str | None) -> tuple[float, float, float, float] | None:
    parts = (text or "").split()
    if len(parts) != 4:
        return None
    x, y, w, h = map(_number, parts)
    if x is None or y is None or not w or not h:
        return None
    if w > 1 or h > 1 or x + w > 1.000001 or y + h > 1.000001:
        return None
    return x, y, w, h


def _position(text: str | None) -> tuple[float, float, float, float] | None:
    """FTB's ``_POSITION x1 y1 x2 y2`` (pixels) as top, left, height, width."""

    if not text:
        return None
    parts = [_number(part) for part in text.replace(",", " ").split()]
    if len(parts) != 4 or any(part is None for part in parts):
        return None
    x1, y1, x2, y2 = parts  # type: ignore[misc]
    if x2 <= x1 or y2 <= y1:
        return None
    return (y1, x1, y2 - y1, x2 - x1)
