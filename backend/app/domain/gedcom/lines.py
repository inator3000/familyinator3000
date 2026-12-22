"""GEDCOM lines into a tree of records, within limits.

A line is ``level [@xref@] TAG [value]``. ``CONC`` / ``CONT`` lines are
joined into their parent's value here (CONT with a line break), so no
later step sees them. Escapes: GEDCOM 5.5.x writes ``@@`` for every ``@``
in a value, 7.0 only for a value that starts with ``@``.

Hostile input is bounded rather than trusted: the line count, the depth,
the records, one value's length and the text kept in total. A line that
breaks the grammar is reported with its number; a line without a level
right after a value is taken as its continuation (some programs wrap long
notes that way).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass

LINE_BREAK = re.compile(r"\r\n|\r|\n")
_LINE = re.compile(r"^\s*(\d{1,3})\s+(?:(@[^@\s]+@)\s+)?([A-Za-z0-9_]+)(?:[ \t](.*))?$")
POINTER = re.compile(r"^@[^@#\s][^@\s]*@$")
# Text nobody can store: NUL, and halves of surrogate pairs.
_V7_ESCAPE = re.compile(r"(^|\n)@@")
_UNSTORABLE = re.compile(r"[\x00\ud800-\udfff]")


@dataclass(frozen=True, slots=True)
class Limits:
    max_lines: int = 1_000_000
    max_depth: int = 32
    max_records: int = 400_000
    # One value after CONC / CONT, in characters.
    max_value: int = 1_000_000
    # All values together.
    max_text: int = 96 * 1024 * 1024


class GedcomError(ValueError):
    """The file cannot be read as GEDCOM; ``code`` names why."""

    def __init__(self, code: str, message: str, line: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.line = line


@dataclass(slots=True, eq=False)
class Node:
    level: int
    tag: str
    value: str | None = None
    xref: str | None = None
    line: int = 0
    # Most lines have none: they share one empty tuple (``add`` makes the list).
    children: Sequence[Node] = ()

    def add(self, child: Node) -> None:
        if self.children:
            self.children.append(child)  # type: ignore[attr-defined]
        else:
            self.children = [child]

    @property
    def pointer(self) -> str | None:
        """The xref this line points to (``@I1@``), or None."""

        if self.value is not None and POINTER.match(self.value):
            return self.value
        return None

    def first(self, tag: str) -> Node | None:
        for child in self.children:
            if child.tag == tag:
                return child
        return None

    def all(self, tag: str) -> list[Node]:
        return [child for child in self.children if child.tag == tag]

    def text(self, tag: str) -> str | None:
        child = self.first(tag)
        return child.value if child is not None else None


@dataclass
class Parsed:
    records: list[Node]
    lines: int
    # (line number, the line's start) of lines that broke the grammar.
    bad_lines: list[tuple[int, str]]
    bad_line_count: int
    # Lines joined to the value above because they had no level.
    wrapped_lines: int
    # Values cut at ``max_value``.
    cut_values: int
    # NUL characters and lone surrogates removed.
    unstorable: int
    # NOTE and SNOTE lines.
    notes: int = 0
    version: str | None = None


def clean(text: str) -> tuple[str, int]:
    """``text`` without NUL and with lone surrogates as U+FFFD."""

    if _UNSTORABLE.search(text) is None:
        return text, 0
    count = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return "" if match.group(0) == "\x00" else "�"

    return _UNSTORABLE.sub(replace, text), count


class _Value:
    """A value being joined from CONC / CONT parts, kept as a list."""

    __slots__ = ("length", "node", "parts")

    def __init__(self, node: Node) -> None:
        first = node.value or ""
        self.node = node
        self.parts = [first]
        self.length = len(first)


def _version(records: list[Node]) -> str | None:
    head = next((record for record in records if record.tag == "HEAD"), None)
    if head is None:
        return None
    gedc = head.first("GEDC")
    return gedc.text("VERS") if gedc is not None else None


DEFAULT_LIMITS = Limits()
MAX_KEPT_TAGS = 10_000


def too_many_lines(limits: Limits) -> GedcomError:
    return GedcomError(
        "too_many_lines", f"The file has more than {limits.max_lines:,} lines", limits.max_lines + 1
    )


class _Lines:
    """The lines of a text that comes in pieces, each but the last ending with a line
    break: a million lines are never all in memory next to what they become."""

    def __init__(self, pieces: Iterable[str]) -> None:
        self.pieces = pieces
        self.unstorable = 0

    def __iter__(self) -> Iterator[str]:
        rest = ""
        for piece in self.pieces:
            text, unstorable = clean(piece)
            self.unstorable += unstorable
            found = LINE_BREAK.split(rest + text)
            rest = found.pop()
            yield from found
        yield rest


def parse(text: str | Iterable[str], limits: Limits = DEFAULT_LIMITS) -> Parsed:
    """The records of a text, whole or in pieces (``encoding.Reader.pieces``)."""

    source = _Lines((text,) if isinstance(text, str) else text)
    records: list[Node] = []
    stack: list[Node] = []
    joined: dict[int, _Value] = {}
    bad: list[tuple[int, str]] = []
    bad_count = wrapped = cut = notes = 0
    # Each tag's text once, however many lines have it.
    tags: dict[str, str] = {}
    record_count = 0
    kept = 0
    last: Node | None = None
    number = 0
    for number, raw in enumerate(source, start=1):
        if number > limits.max_lines:
            raise too_many_lines(limits)
        if not raw.strip():
            continue
        match = _LINE.match(raw)
        if match is None:
            if last is not None and not raw[:1].isdigit():
                # A wrapped line: the rest of the value above.
                wrapped += 1
                value = joined.setdefault(id(last), _Value(last))
                piece = raw
                if value.length + 1 + len(piece) > limits.max_value:
                    cut += 1
                    continue
                value.parts.append("\n" + piece)
                value.length += 1 + len(piece)
                kept += len(piece)
                continue
            bad_count += 1
            if len(bad) < 10:
                bad.append((number, raw[:80]))
            continue
        level = int(match.group(1))
        xref, written, value_text = match.group(2), match.group(3), match.group(4)
        tag = tags.get(written)
        if tag is None:
            tag = written.upper()
            if len(tags) < MAX_KEPT_TAGS:
                tags[written] = tag
        if level > limits.max_depth:
            raise GedcomError(
                "too_deep", f"Line {number} nests deeper than {limits.max_depth} levels", number
            )
        kept += len(value_text or "")
        if kept > limits.max_text:
            raise GedcomError("too_much_text", "The file holds more text than allowed", number)
        if tag in ("CONC", "CONT") and level > 0 and stack and stack[-1].level == level - 1:
            parent = stack[-1]
            value = joined.setdefault(id(parent), _Value(parent))
            piece = ("\n" if tag == "CONT" else "") + (value_text or "")
            if value.length + len(piece) > limits.max_value:
                if value.length < limits.max_value:
                    cut += 1
                    room = limits.max_value - value.length
                    value.parts.append(piece[:room])
                    value.length = limits.max_value
                continue
            value.parts.append(piece)
            value.length += len(piece)
            continue
        if level == 0:
            record_count += 1
            if record_count > limits.max_records:
                raise GedcomError(
                    "too_many_records",
                    f"The file has more than {limits.max_records:,} records",
                    number,
                )
            node = Node(0, tag, value_text, xref, number)
            records.append(node)
            stack = [node]
        else:
            while stack and stack[-1].level >= level:
                stack.pop()
            if not stack:
                bad_count += 1
                if len(bad) < 10:
                    bad.append((number, raw[:80]))
                last = None
                continue
            # A skipped level (1 then 3) hangs under the line above.
            node = Node(level, tag, value_text, xref, number)
            stack[-1].add(node)
            stack.append(node)
        if value_text is not None and len(value_text) > limits.max_value:
            node.value = value_text[: limits.max_value]
            cut += 1
        if tag in ("NOTE", "SNOTE"):
            notes += 1
        last = node
    # Join the CONC / CONT parts.
    for value in joined.values():
        value.node.value = "".join(value.parts)
    parsed = Parsed(records, number, bad, bad_count, wrapped, cut, source.unstorable, notes)
    parsed.version = _version(records)
    _unescape(records, parsed.version)
    return parsed


def is_v7(version: str | None) -> bool:
    return bool(version) and version.strip().startswith("7")


def _unescape(records: list[Node], version: str | None) -> None:
    seven = is_v7(version)
    pending = list(records)
    while pending:
        node = pending.pop()
        value = node.value
        if value is not None and "@@" in value and not POINTER.match(value):
            if seven:
                # 7.0 escapes a leading @ of the line and of each CONT line.
                node.value = _V7_ESCAPE.sub(r"\1@", value)
            else:
                node.value = value.replace("@@", "@")
        if node.value is not None and node.value.strip() == "":
            node.value = None
        pending.extend(node.children)


__all__ = ["GedcomError", "Limits", "Node", "Parsed", "clean", "is_v7", "parse", "too_many_lines"]
