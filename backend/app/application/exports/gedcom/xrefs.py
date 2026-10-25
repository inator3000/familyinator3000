"""The file's pointers: stable per archive, the imported xref kept when it is free."""

from __future__ import annotations

from collections import defaultdict
from uuid import UUID

from app.application.exports.gedcom.tables import (
    _V7_XREF,
    _V551_XREF,
)

# -- xrefs ---------------------------------------------------------------------------------


def _natural(xref: str) -> tuple:
    letters = xref.strip("@").rstrip("0123456789")
    digits = xref.strip("@")[len(letters) :]
    return (letters, int(digits) if digits else -1, xref)


class Xrefs:
    """The export's pointers: imported ones where free and valid, then new."""

    def __init__(self, v7: bool) -> None:
        self.valid = _V7_XREF if v7 else _V551_XREF
        self.used: set[str] = {"@VOID@"}
        self.of: dict[tuple[str, UUID], str] = {}
        # (import, the xref in that file) -> the export's xref.
        self.imported: dict[tuple[UUID, str], str] = {}
        self._counters: dict[str, int] = defaultdict(int)

    def claim(self, key: tuple[str, UUID], wanted: str | None) -> None:
        if wanted and self.valid.match(wanted) and wanted not in self.used:
            self.used.add(wanted)
            self.of[key] = wanted

    def fresh(self, key: tuple[str, UUID], prefix: str) -> None:
        if key in self.of:
            return
        while True:
            self._counters[prefix] += 1
            candidate = f"@{prefix}{self._counters[prefix]}@"
            if candidate not in self.used:
                break
        self.used.add(candidate)
        self.of[key] = candidate
