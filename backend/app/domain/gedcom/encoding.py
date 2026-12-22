"""Which character set a GEDCOM file is in, and its text.

The order of trust: a byte-order mark, then the user's choice, then
``HEAD.CHAR`` checked against the bytes. Programs often declare one set
and write another: ``CHAR ANSEL`` or ``CHAR ANSI`` over UTF-8, and
Ukrainian / Russian programs write ``CHAR ANSI`` over Windows-1251 Cyrillic.
Those mismatches are detected and reported; the user can override.
"""

from __future__ import annotations

import codecs
import re
from collections.abc import Iterator
from dataclasses import dataclass

from app.domain.gedcom import ansel

ENCODINGS = (
    "utf-8",
    "utf-16-le",
    "utf-16-be",
    "ansel",
    "ascii",
    "windows-1251",
    "windows-1252",
    "ibm-pc",
    "macintosh",
)
_LABELS = {
    "utf-8": "UTF-8",
    "utf-16-le": "UTF-16 LE",
    "utf-16-be": "UTF-16 BE",
    "ansel": "ANSEL",
    "ascii": "ASCII",
    "windows-1251": "Windows-1251 (Cyrillic)",
    "windows-1252": "Windows-1252 (Western)",
    "ibm-pc": "IBM PC (code page 437)",
    "macintosh": "Mac Roman",
}
_CODECS = {
    "windows-1251": "cp1251",
    "windows-1252": "cp1252",
    "ibm-pc": "cp437",
    "macintosh": "mac_roman",
}
# HEAD.CHAR values (upper-cased, blanks and dashes removed) → an encoding.
# ANSI means the machine's code page: Western unless the bytes say Cyrillic.
_DECLARED = {
    "UTF8": "utf-8",
    "UNICODE": "utf-8",
    "UTF16": "utf-16-le",
    "ANSEL": "ansel",
    "ASCII": "ascii",
    "ANSI": "windows-1252",
    "WINDOWS1252": "windows-1252",
    "CP1252": "windows-1252",
    "ISO88591": "windows-1252",
    "LATIN1": "windows-1252",
    "WINDOWS1251": "windows-1251",
    "CP1251": "windows-1251",
    "WIN1251": "windows-1251",
    "CYRILLIC": "windows-1251",
    "IBMPC": "ibm-pc",
    "IBMWINDOWS": "windows-1252",
    "MACINTOSH": "macintosh",
}
# Read before any limit applies, so both patterns below cost time in proportion to the
# bytes whatever these hold: a search never starts twice inside one run of blanks or
# letters. Lines end with CR, LF or both.
_CHAR_LINE = re.compile(rb"(?:^|[\r\n])[ \t]*+1[ \t]++CHAR[ \t]++([^\r\n]*)")
# A Cyrillic word in Windows-1251: three or more letters from 0xC0–0xFF
# (and ё / Ё, і / І, ї / Ї, є / Є, ґ / Ґ).
_CP1251_WORD = re.compile(rb"[\xc0-\xff\xa8\xb8\xb2\xb3\xaf\xbf\xaa\xba\xa5\xb4]{3,}")
_BREAK = re.compile(rb"\r\n|\r|\n")
# How much of a file is decoded at a time, in bytes (a longer line is decoded whole).
BLOCK = 1024 * 1024
_HIGH = re.compile(rb"[\x80-\xff]")
_HIGH_BYTES = bytes(range(0x80, 0x100))
_HIGH_WORD = re.compile(rb"(?<![A-Za-z\x80-\xff])[A-Za-z]*+[\x80-\xff][A-Za-z\x80-\xff]*+")


@dataclass(frozen=True)
class Decoded:
    text: str
    encoding: str
    # HEAD.CHAR as written (None: the file has none).
    declared: str | None
    # How the encoding was chosen: bom, override, declared, detected, default.
    reason: str
    # Bytes that did not decode and became U+FFFD.
    replaced: int

    @property
    def label(self) -> str:
        return label(self.encoding)


def label(encoding: str) -> str:
    return _LABELS.get(encoding, encoding)


def _declared(data: bytes) -> str | None:
    head = data[:65536]
    match = _CHAR_LINE.search(head)
    if match is None:
        return None
    return match.group(1).decode("ascii", "replace").strip() or None


def _normalised(declared: str) -> str | None:
    key = re.sub(r"[\s_-]", "", declared.upper())
    return _DECLARED.get(key)


def _is_utf8(data: bytes) -> bool:
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        for start in range(0, len(data), BLOCK):
            decoder.decode(data[start : start + BLOCK])
        decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return False
    return True


def _mostly_utf8(data: bytes, bad_per: int = 100) -> bool:
    """Valid UTF-8 apart from a few bytes: at most one bad byte in
    ``bad_per`` of those above 0x7F."""

    sample = data[: 4 * 1024 * 1024]
    high = len(sample) - len(sample.translate(None, _HIGH_BYTES))
    if high == 0:
        return True
    bad = sample.decode("utf-8", errors="replace").count("\ufffd")
    return bad * bad_per <= high


def looks_cp1251(data: bytes) -> bool:
    """Most words with bytes above 0x7F are runs of Cyrillic letters."""

    words = _HIGH_WORD.findall(data[: 4 * 1024 * 1024])
    if len(words) < 3:
        return False
    cyrillic = sum(1 for word in words if _CP1251_WORD.search(word))
    return cyrillic * 2 > len(words)


def _utf16_without_bom(data: bytes) -> str | None:
    head = data[:2]
    if head == b"0\x00":
        return "utf-16-le"
    if head == b"\x000":
        return "utf-16-be"
    return None


def _decode_as(data: bytes, encoding: str) -> tuple[str, int]:
    if encoding == "ansel":
        return ansel.decode(data)
    name = "ascii" if encoding == "ascii" else _CODECS.get(encoding, encoding)
    text = codecs.decode(data, name, errors="replace")
    replaced = text.count("�")
    return text, replaced


def detect(data: bytes, override: str | None = None) -> tuple[str, str | None, str]:
    """The encoding to read ``data`` with, the declared CHAR and the reason."""

    if data.startswith(codecs.BOM_UTF8):
        return "utf-8", _declared(data[3:]), "bom"
    if data.startswith(codecs.BOM_UTF16_LE):
        return "utf-16-le", None, "bom"
    if data.startswith(codecs.BOM_UTF16_BE):
        return "utf-16-be", None, "bom"
    unmarked = _utf16_without_bom(data)
    if override is not None:
        return override, _declared(data) if unmarked is None else None, "override"
    if unmarked is not None:
        return unmarked, None, "detected"
    declared = _declared(data)
    wanted = _normalised(declared) if declared else None
    has_high = _HIGH.search(data) is not None
    if wanted == "utf-8":
        if _is_utf8(data) or _mostly_utf8(data, bad_per=4):
            # A declared UTF-8 file stays UTF-8 unless most of its bytes
            # above 0x7F fail; stray ones (a Word apostrophe) are counted.
            return "utf-8", declared, "declared"
        return ("windows-1251" if looks_cp1251(data) else "windows-1252"), declared, "detected"
    if has_high and (_is_utf8(data) or wanted is None and _mostly_utf8(data)):
        # 8-bit sets over bytes that are valid UTF-8: the file is UTF-8.
        return "utf-8", declared, "detected" if declared else "default"
    eight_bit = (None, "windows-1252", "ascii", "ibm-pc", "macintosh")
    if wanted in eight_bit and has_high and looks_cp1251(data):
        return "windows-1251", declared, "detected"
    if wanted is not None:
        return wanted, declared, "declared"
    return ("utf-8" if not has_high else "windows-1252"), declared, "default"


class Reader:
    """A file's text a piece at a time, so the whole of it is never in memory: one
    character outside Latin would make every character of it take two or four bytes."""

    def __init__(self, data: bytes, override: str | None = None) -> None:
        self.encoding, self.declared, self.reason = detect(data, override)
        self.replaced = 0
        self._data = data
        self._start = 0
        if self.reason == "bom":
            self._start = 3 if self.encoding == "utf-8" else 2

    @property
    def _wide(self) -> bool:
        return self.encoding.startswith("utf-16")

    def line_count(self) -> int | None:
        """How many lines the file has; None where that takes decoding it (UTF-16)."""

        if self._wide:
            return None
        data = self._data
        return data.count(b"\n") + data.count(b"\r") - data.count(b"\r\n") + 1

    def pieces(self) -> Iterator[str]:
        """The text in order; every piece but the last ends with a line break."""

        self.replaced = 0
        if self._wide:
            yield from self._wide_pieces()
            return
        data, start = self._data, self._start
        while start < len(data):
            found = _BREAK.search(data, start + BLOCK)
            end = found.end() if found is not None else len(data)
            text, replaced = _decode_as(data[start:end], self.encoding)
            self.replaced += replaced
            yield text
            start = end

    def _wide_pieces(self) -> Iterator[str]:
        decoder = codecs.getincrementaldecoder(self.encoding)(errors="replace")
        held: list[str] = []
        for start in range(self._start, len(self._data), BLOCK):
            block = self._data[start : start + BLOCK]
            text = decoder.decode(block, final=start + BLOCK >= len(self._data))
            self.replaced += text.count("\ufffd")
            # A CR at the very end may be half of a line break.
            cut = max(text.rfind("\n"), text.rfind("\r", 0, max(len(text) - 1, 0))) + 1
            held.append(text[:cut])
            if cut:
                yield "".join(held)
                held.clear()
                held.append(text[cut:])
            else:
                held.append(text)
        if rest := "".join(held):
            yield rest

    def result(self, text: str = "") -> Decoded:
        return Decoded(text, self.encoding, self.declared, self.reason, self.replaced)


def decode(data: bytes, override: str | None = None) -> Decoded:
    reader = Reader(data, override)
    return reader.result("".join(reader.pieces()))


__all__ = ["ENCODINGS", "Decoded", "Reader", "decode", "detect", "label", "looks_cp1251"]
