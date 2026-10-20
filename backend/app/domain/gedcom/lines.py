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
from dataclasses import dataclass, field

LINE_BREAK = re.compile(r"\r\n|\r|\n")
_LINE = re.compile(r"^\s*(\d{1,3})\s+(?:(@[^@\s]+@)\s+)?([A-Za-z0-9_]+)(?:[ \t](.*))?$")
POINTER = re.compile(r"^@[^@#\s][^@\s]*@$")
# Text nobody can store: NUL, and halves of surrogate pairs.
_V7_ESCAPE = re.compile(r"(^|\n)@@")
_UNSTORABLE = re.compile(r"[\x00\ud800-\udfff]")


@dataclass(frozen=True, slots=True)
class Limits:
    max_lines: int = 2_000_000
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
    children: list[Node] = field(default_factory=list)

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
    version: str | None = None


def clean(text: str) -> tuple[str, int]:
    """``text`` without NUL and with lone surrogates as U+FFFD."""

    count = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return "" if match.group(0) == "\x00" else "�"

    return _UNSTORABLE.sub(replace, text), count


class _Value:
    """A value being joined from CONC / CONT parts, kept as a list."""

    __slots__ = ("length", "parts")

    def __init__(self, first: str) -> None:
        self.parts = [first]
        self.length = len(first)


def _version(records: list[Node]) -> str | None:
    head = next((record for record in records if record.tag == "HEAD"), None)
    if head is None:
        return None
    gedc = head.first("GEDC")
    return gedc.text("VERS") if gedc is not None else None


DEFAULT_LIMITS = Limits()


def parse(text: str, limits: Limits = DEFAULT_LIMITS) -> Parsed:
    text, unstorable = clean(text)
    records: list[Node] = []
    stack: list[Node] = []
    joined: dict[int, _Value] = {}
    bad: list[tuple[int, str]] = []
    bad_count = wrapped = cut = 0
    record_count = 0
    kept = 0
    last: Node | None = None
    number = 0
    for number, raw in enumerate(LINE_BREAK.split(text), start=1):
        if number > limits.max_lines:
            raise GedcomError(
                "too_many_lines", f"The file has more than {limits.max_lines:,} lines", number
            )
        if not raw.strip():
            continue
        match = _LINE.match(raw)
        if match is None:
            if last is not None and not raw[:1].isdigit():
                # A wrapped line: the rest of the value above.
                wrapped += 1
                value = joined.setdefault(id(last), _Value(last.value or ""))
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
        xref, tag, value_text = match.group(2), match.group(3).upper(), match.group(4)
        if level > limits.max_depth:
            raise GedcomError(
                "too_deep", f"Line {number} nests deeper than {limits.max_depth} levels", number
            )
        kept += len(value_text or "")
        if kept > limits.max_text:
            raise GedcomError("too_much_text", "The file holds more text than allowed", number)
        if tag in ("CONC", "CONT") and level > 0 and stack and stack[-1].level == level - 1:
            parent = stack[-1]
            value = joined.setdefault(id(parent), _Value(parent.value or ""))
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
            stack[-1].children.append(node)
            stack.append(node)
        if value_text is not None and len(value_text) > limits.max_value:
            node.value = value_text[: limits.max_value]
            cut += 1
        last = node
    # Join the CONC / CONT parts (by the node's identity) in one pass.
    if joined:
        pending = list(records)
        while pending:
            node = pending.pop()
            value = joined.get(id(node))
            if value is not None:
                node.value = "".join(value.parts)
            pending.extend(node.children)
    parsed = Parsed(records, number, bad, bad_count, wrapped, cut, unstorable)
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


__all__ = ["GedcomError", "Limits", "Node", "Parsed", "clean", "is_v7", "parse"]
