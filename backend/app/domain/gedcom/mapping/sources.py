"""SOUR and REPO records, and the citations that point to them."""

from __future__ import annotations

from app.domain.gedcom.lines import Node
from app.domain.gedcom.mapping.base import MapperBase
from app.domain.gedcom.mapping.records import (
    ADDRESS,
    AUTHOR,
    CALL_NUMBER,
    MAX_CITATIONS,
    NOTE,
    PAGE,
    QUALITY,
    REPOSITORY_NAME,
    SHORT_NAME,
    SHORT_TEXT,
    SOURCE_KINDS,
    SOURCE_KINDS_BY_MEDIUM,
    URL,
    CitationRec,
    RepositoryRec,
    SourceRec,
    raw,
)


class SourceMapper(MapperBase):
    """Citations, repositories and sources."""

    def citation(self, node: Node, where: str) -> CitationRec | None:
        cite = CitationRec()
        pointer = node.pointer
        if pointer is not None:
            record = self.index.get(pointer)
            if record is None or record.tag != "SOUR":
                self.report.warn("broken_pointer", f"{where}: SOUR {pointer}")
                return None
            cite.source_xref = pointer
        else:
            title = self.line(node.value, SHORT_TEXT, "source")
            if title is None:
                self.report.warn("empty_citation", where)
                return None
            cite.inline_title = title
        excerpts = []
        notes: list[Node] = []
        for child in node.children:
            if child.tag == "PAGE":
                cite.page = self.line(child.value, PAGE, "citation page")
            elif child.tag == "QUAY":
                quality = QUALITY.get((child.value or "").strip())
                if quality is None:
                    self.keep(cite, child, where)
                cite.quality = quality
            elif child.tag == "DATA":
                rest = []
                for data in child.children:
                    if data.tag == "TEXT" and data.value:
                        excerpts.append(data.value)
                    else:
                        rest.append(data)
                if rest:
                    kept = Node(child.level, "DATA", child.value, None, child.line, rest)
                    cite.ext.append(raw(kept))
            elif child.tag == "TEXT" and child.value:
                excerpts.append(child.value)
            elif child.tag in ("NOTE", "SNOTE"):
                notes.append(child)
            else:
                self.keep(cite, child, where)
        cite.excerpt = self.cut("\n\n".join(excerpts), NOTE, "citation text") if excerpts else None
        cite.note = self.cut(self.notes(notes), NOTE, "citation note")
        self.keep_note_lines(cite, notes)
        return cite

    def citations(self, nodes: list[Node], where: str) -> list[CitationRec]:
        found = [cite for node in nodes if (cite := self.citation(node, where))]
        if len(found) > MAX_CITATIONS:
            self.report.warn("too_many_citations", where)
            found = found[:MAX_CITATIONS]
        return found

    def repository(self, node: Node) -> RepositoryRec:
        repo = RepositoryRec(xref=node.xref or "")
        where = node.xref or f"line {node.line}"
        notes = []
        for child in node.children:
            if child.tag == "NAME":
                repo.name = self.line(child.value, REPOSITORY_NAME, "repository") or ""
            elif child.tag == "ADDR":
                repo.address = self.cut(_address(child), ADDRESS, "address")
                if child.children:
                    repo.orig["addr"] = raw(child)
            elif child.tag in ("WWW", "_URL", "URL"):
                repo.url = self.line(child.value, URL, "url")
                repo.orig["url_tag"] = child.tag
            elif child.tag == "_ABBR" and child.value:
                repo.short_name = self.line(child.value, SHORT_NAME, "repository short name")
            elif child.tag in ("NOTE", "SNOTE"):
                notes.append(child)
            else:
                self.keep(repo, child, where)
        if not repo.name:
            repo.name = "Unnamed repository"
            repo.orig["no_name"] = True
        repo.note = self.cut(self.notes(notes), NOTE, "repository note")
        self.keep_note_lines(repo, notes)
        return repo

    def source(self, node: Node) -> SourceRec:
        source = SourceRec(xref=node.xref or "")
        where = node.xref or f"line {node.line}"
        notes = []
        objes = []
        for child in node.children:
            tag = child.tag
            if tag == "TITL":
                source.title = self.line(child.value, SHORT_TEXT, "source title") or ""
            elif tag == "ABBR" and not source.title:
                source.title = self.line(child.value, SHORT_TEXT, "source title") or ""
                source.orig["abbr_title"] = True
            elif tag == "AUTH":
                source.author = self.line(child.value, AUTHOR, "author")
            elif tag == "REPO" and child.pointer and source.repository_xref is None:
                if self.index.get(child.pointer) is None:
                    self.report.warn("broken_pointer", f"{where}: REPO {child.value}")
                    continue
                source.repository_xref = child.pointer
                for part in child.children:
                    if part.tag == "CALN" and source.call_number is None:
                        source.call_number = self.line(part.value, CALL_NUMBER, "call number")
                        medium = (part.text("MEDI") or "").strip().upper()
                        if medium in SOURCE_KINDS_BY_MEDIUM:
                            source.kind = SOURCE_KINDS_BY_MEDIUM[medium]
                        if part.children:
                            source.orig["caln"] = raw(part)
                    else:
                        source.orig.setdefault("repo_ext", []).append(raw(part))
            elif tag == "DATA":
                rest = []
                for data in child.children:
                    if (
                        data.tag == "EVEN"
                        and "data_even" not in source.orig
                        and (data.first("DATE") is not None or data.first("PLAC") is not None)
                    ):
                        if source.date is None:
                            source.date, _ = self.date(data.first("DATE"), f"{where} DATA")
                        source.place = self.place(data.first("PLAC"))
                        source.orig["data_even"] = raw(data)
                    else:
                        rest.append(data)
                if rest:
                    source.ext.append(
                        raw(Node(child.level, "DATA", child.value, None, child.line, rest))
                    )
            elif tag in ("DATE", "_DATE") and source.date is None:
                source.date, _ = self.date(child, where)
                source.orig["date_tag"] = True
            elif tag in ("WWW", "_URL", "URL", "_LINK"):
                source.url = self.line(child.value, URL, "url")
                source.orig["url_tag"] = tag
            elif tag in ("_TYPE", "_MEDI", "MEDI"):
                value = (child.value or "").strip()
                kind = SOURCE_KINDS_BY_MEDIUM.get(value.upper()) or (
                    value.lower() if value.lower() in SOURCE_KINDS else None
                )
                if kind is not None and not child.children:
                    source.kind = kind
                    source.orig["kind_tag"] = [tag, value]
                else:
                    self.keep(source, child, where)
            elif tag in ("NOTE", "SNOTE"):
                notes.append(child)
            elif tag == "OBJE":
                objes.append(child)
            else:
                self.keep(source, child, where)
        if not source.title:
            source.title = "Untitled source"
            source.orig["no_title"] = True
        source.note = self.cut(self.notes(notes), NOTE, "source note")
        self.keep_note_lines(source, notes)
        source.media = self.media_refs(objes, where)
        return source


def _address(node: Node) -> str | None:
    # Only the first ``ADDRESS`` characters are kept (the caller cuts to them), so no more
    # than a little over them is gathered or searched.
    own = (node.value or "").strip()[: ADDRESS + 1]
    lines = [own] if own else []
    size = len(own)
    parts = ("ADR1", "ADR2", "ADR3", "CITY", "STAE", "POST", "CTRY")
    for child in node.children:
        if size > ADDRESS:
            break
        if child.tag in parts and child.value and child.value not in own:
            lines.append(child.value)
            size += len(child.value) + 1
    return "\n".join(lines) or None
