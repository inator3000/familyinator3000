"""A tree of GEDCOM lines as text, for GEDCOM 7.0 or 5.5.1.

A value with line breaks becomes ``CONT`` lines. 5.5.1 also caps a line at
255 characters and splits a longer value with ``CONC`` (never next to a
space, which some readers drop); 7.0 has no ``CONC``. Escapes: 5.5.1 doubles
every ``@`` in a text value, 7.0 only a leading one; pointers and calendar
escapes are written as they are. Text nobody can read back (NUL, other control characters,
halves of surrogate pairs) is left out.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

# 5.5.1: a line is at most 255 characters; a value piece is cut well below.
_PIECE = 200
_UNWRITABLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")
_BREAK = re.compile(r"\r\n|\r|\n")


@dataclass(slots=True, eq=False)
class Line:
    tag: str
    value: str | None = None
    xref: str | None = None
    # ``value`` is written without escapes: an ``@X1@`` pointer, a 5.5.1
    # ``@#DJULIAN@`` date.
    verbatim: bool = False
    children: list[Line] = field(default_factory=list)

    def add(self, tag: str, value: str | None = None, *, verbatim: bool = False) -> Line:
        line = Line(tag, value, verbatim=verbatim)
        self.children.append(line)
        return line

    def put(self, tag: str, value: str | None) -> Line | None:
        """A line only when there is a value."""

        if value is None or value == "":
            return None
        return self.add(tag, value)

    def first(self, tag: str) -> Line | None:
        return next((child for child in self.children if child.tag == tag), None)


def clean(text: str) -> str:
    return _UNWRITABLE.sub("", text)


def _escape(text: str, v7: bool) -> str:
    if v7:
        return "@" + text if text.startswith("@") else text
    return text.replace("@", "@@")


def _pieces(text: str) -> list[str]:
    """``text`` in pieces of about ``_PIECE`` characters, none cut next to a space."""

    pieces = []
    while len(text) > _PIECE:
        cut = _PIECE
        while cut > _PIECE // 2 and (text[cut - 1] == " " or text[cut] == " "):
            cut -= 1
        if text[cut - 1] == " " or text[cut] == " ":
            cut = _PIECE
        pieces.append(text[:cut])
        text = text[cut:]
    pieces.append(text)
    return pieces


def _one(level: int, line: Line, v7: bool) -> Iterator[str]:
    head = f"{level} {line.xref} {line.tag}" if line.xref else f"{level} {line.tag}"
    if line.value is None or line.value == "":
        yield head
        return
    if line.verbatim:
        yield f"{head} {line.value}"
        return
    rows = _BREAK.split(clean(line.value))
    for index, row in enumerate(rows):
        row = _escape(row, v7)
        pieces = [row] if v7 else _pieces(row)
        for number, piece in enumerate(pieces):
            if index == 0 and number == 0:
                yield f"{head} {piece}" if piece else head
            else:
                tag = "CONT" if number == 0 else "CONC"
                yield f"{level + 1} {tag} {piece}" if piece else f"{level + 1} {tag}"


def lines(records: list[Line], *, v7: bool) -> Iterator[str]:
    """Every line of ``records`` (level 0 each), without line ends."""

    for record in records:
        pending: list[tuple[int, Line]] = [(0, record)]
        while pending:
            level, line = pending.pop()
            yield from _one(level, line, v7)
            pending.extend((level + 1, child) for child in reversed(line.children))


__all__ = ["Line", "clean", "lines"]
