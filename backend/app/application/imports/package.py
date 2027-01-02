"""An uploaded GEDCOM: a bare ``.ged``, or a ZIP holding one ``.ged`` and
its media (Family Tree Builder and Gramps packages, GEDZIP ``.gdz``).

Nothing in the upload is trusted. A ZIP's entries are counted, a member is
never read past its limit whatever size it declares (a member that unpacks
to more than it says is cut off at the limit and refused), encrypted
members are refused, and member names are only ever looked up, never used
as paths.
"""

from __future__ import annotations

import asyncio
import posixpath
import re
import struct
import unicodedata
import weakref
import zipfile
from collections.abc import AsyncIterator, Iterable, Iterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

import anyio

from app.domain.gedcom import encoding, lines, mapping
from app.domain.gedcom.lines import GedcomError
from app.ports.imports import ImportLimits

_ZIP_MAGIC = b"PK\x03\x04"
_GEDCOM_SUFFIXES = (".ged", ".gedcom")
_CHUNK = 1024 * 1024
_PERCENT = re.compile(r"%[0-9A-Fa-f]{2}")
_DRIVE = re.compile(r"^[a-zA-Z]:/")
# The central directory a ZIP may declare per allowed entry, in bytes: a
# long Cyrillic path with its extra fields fits, while a directory of
# millions of minimal entries is refused before anything parses it.
_DIRECTORY_PER_ENTRY = 512
# Path tails a member is found by, at most this many segments long.
_TAIL_SEGMENTS = 16
# Errors ``zipfile`` raises on a corrupt or unusual archive.
_ZIP_ERRORS = (zipfile.BadZipFile, OSError, ValueError, NotImplementedError, EOFError, struct.error)


@dataclass(frozen=True, slots=True)
class PackageLimits:
    # The GEDCOM text itself, in bytes.
    max_gedcom_bytes: int = 64 * 1024 * 1024
    max_entries: int = 20_000
    line_limits: lines.Limits = lines.DEFAULT_LIMITS


def limits_from(limits: ImportLimits) -> PackageLimits:
    return PackageLimits(
        max_gedcom_bytes=limits.max_gedcom_bytes,
        max_entries=limits.max_entries,
        line_limits=lines.Limits(max_lines=limits.max_lines, max_records=limits.max_records),
    )


_READ_SLOTS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_FILES_SLOTS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def _slot_of(slots: weakref.WeakKeyDictionary) -> anyio.Lock:
    """The lock of this process (one per event loop)."""

    loop = asyncio.get_running_loop()
    slot = slots.get(loop)
    if slot is None:
        slot = slots[loop] = anyio.Lock()
    return slot


@asynccontextmanager
async def read_slot() -> AsyncIterator[None]:
    """One parse at a time per process: a parsed file is held until its
    preview is stored or its import ends."""

    async with _slot_of(_READ_SLOTS):
        yield


@asynccontextmanager
async def files_slot() -> AsyncIterator[None]:
    """The files of one ZIP at a time per process are held in memory. Apart
    from ``read_slot``, which a running import keeps until its end."""

    async with _slot_of(_FILES_SLOTS):
        yield


class MemberUnreadable(Exception):
    """A ZIP member that cannot be read: ``too_large``, ``encrypted``, ``broken``."""


@dataclass
class Package:
    path: Path
    gedcom_name: str
    gedcom_bytes: int
    archive: zipfile.ZipFile | None
    # Normalised member path (case-folded) → the member, and base name → members.
    members: dict[str, zipfile.ZipInfo]
    by_name: dict[str, list[zipfile.ZipInfo]]
    # Every path tail (``b/c.jpg`` of ``a/b/c.jpg``, the whole path too) → members.
    tails: dict[str, list[zipfile.ZipInfo]] = field(default_factory=dict)
    # What ``match`` found: each path's member, and the members it left undecided.
    found: dict[str, zipfile.ZipInfo] = field(default_factory=dict)
    undecided: list[zipfile.ZipInfo] = field(default_factory=list)

    @property
    def is_zip(self) -> bool:
        return self.archive is not None

    def close(self) -> None:
        if self.archive is not None:
            self.archive.close()

    def match(self, file_paths: Iterable[str]) -> None:
        """Find the member of every ``FILE`` path of the GEDCOM: the same relative path, else
        the longest tail of it that one member has and no other path ends with. So a bare
        name counts only when one path has it: ``One/photo.jpg`` and ``Two/photo.jpg`` never
        share a lone ``photo.jpg``. Such a member is ``undecided``: a member no path took
        with the name of a path that found none."""

        if not self.members:
            return
        paths = {file_path: path_forms(file_path) for file_path in file_paths}
        # Whose path each tail of a member ends: one path's, or several different ones'.
        owners: dict[str, str | None] = {}
        for file_path, forms in paths.items():
            key = path_key(file_path)
            for tail in {tail for form in forms for tail in self._tails(form)}:
                owners[tail] = key if owners.get(tail, key) == key else None
        for file_path, forms in paths.items():
            # A path with a drive is no path inside the ZIP: its tails speak for it.
            whole = () if _cleaned(file_path)[0] else forms
            member = next((self.members[form] for form in whole if form in self.members), None)
            if member is None:
                member = next(
                    (
                        members[0]
                        for form in forms
                        for tail in self._tails(form)
                        if owners[tail] is not None and len(members := self._ending(tail)) == 1
                    ),
                    None,
                )
            if member is not None:
                self.found[file_path] = member
        taken = {member.filename for member in self.found.values()}
        names = {
            form.rsplit("/", 1)[-1]
            for file_path, forms in paths.items()
            if file_path not in self.found
            for form in forms
        }
        self.undecided = [
            member
            for name in sorted(names)
            for member in self.by_name.get(name, ())
            if member.filename not in taken
        ]

    def _ending(self, tail: str) -> Sequence[zipfile.ZipInfo]:
        return self.tails.get(tail, ()) if "/" in tail else self.by_name.get(tail, ())

    def _tails(self, form: str) -> Iterator[str]:
        """The path's tails that a member has too, the longest first."""

        parts = form.split("/")
        for start in range(max(0, len(parts) - _TAIL_SEGMENTS), len(parts)):
            tail = "/".join(parts[start:])
            if self._ending(tail):
                yield tail

    def find(self, file_path: str) -> zipfile.ZipInfo | None:
        """The member ``match`` found for the path."""

        return self.found.get(file_path)

    def read(self, member: zipfile.ZipInfo, max_bytes: int) -> bytes:
        if self.archive is None:
            raise MemberUnreadable("broken")
        if member.flag_bits & 0x1:
            raise MemberUnreadable("encrypted")
        if member.file_size > max_bytes:
            raise MemberUnreadable("too_large")
        return _read_capped(self.archive, member, max_bytes)


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def path_key(file_path: str) -> str:
    """The path as it is compared: two spellings of one file (slashes, a URL's escapes,
    case) are the same; two drives are not."""

    drive, value = _cleaned(unquote(file_path))
    return _fold(drive + value)


def file_key(name: str | None) -> str:
    """The name a file is matched by: without its folders, case-folded, and unescaped when
    the path is a URL (a 7.0 ``FILE``: ``jos%C3%A9.jpg`` is the file ``josé.jpg``)."""

    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    return _fold(unquote(base) if _PERCENT.search(base) else base)[:255]


def _cleaned(text: str) -> tuple[str, str]:
    """A path's drive (``C:/`` or nothing) and the rest of it, with ``/`` between folders."""

    value = text.strip().replace("\\", "/")
    if value.lower().startswith("file://"):
        value = value[7:]
        if value.startswith("/") and _DRIVE.match(value[1:]):
            value = value[1:]
    drive = _DRIVE.match(value)
    value = posixpath.normpath("/" + _DRIVE.sub("", value)).lstrip("/")
    return drive.group() if drive else "", "" if value == "." else value


def path_forms(file_path: str) -> list[str]:
    """ZIP lookup keys, including both literal and URL-decoded spellings."""
    forms = []
    for text in (file_path, unquote(file_path)):
        value = _fold(_cleaned(text)[1])
        if value and value not in forms:
            forms.append(value)
    return forms


def _read_capped(archive: zipfile.ZipFile, member: zipfile.ZipInfo, max_bytes: int) -> bytes:
    parts: list[bytes] = []
    size = 0
    try:
        with archive.open(member) as handle:
            while chunk := handle.read(_CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise MemberUnreadable("too_large")
                parts.append(chunk)
    except (zipfile.BadZipFile, OSError, EOFError, NotImplementedError, RuntimeError) as error:
        raise MemberUnreadable("broken") from error
    except Exception as error:
        # zlib.error and the like from a corrupt stream.
        if isinstance(error, MemberUnreadable):
            raise
        raise MemberUnreadable("broken") from error
    return b"".join(parts)


def _check_directory(path: Path, max_entries: int) -> None:
    """Refuse a ZIP whose end record declares more entries, or a larger
    central directory, than ``max_entries`` allow, before ``zipfile``
    builds an object per entry."""

    with path.open("rb") as handle:
        handle.seek(0, 2)
        size = handle.tell()
        # The end record (22 bytes and a comment of up to 65 535), and the
        # 20 bytes of a zip64 locator in front of it.
        start = max(0, size - (65_535 + 22 + 20))
        handle.seek(start)
        tail = handle.read()
        found = tail.rfind(b"PK\x05\x06")
        if found < 0 or len(tail) - found < 22:
            raise GedcomError("bad_zip", "The ZIP file cannot be read")
        entries, directory = struct.unpack("<HI", tail[found + 10 : found + 16])
        marked = entries == 0xFFFF or directory == 0xFFFFFFFF
        locator = found - 20
        # ``zipfile`` takes the zip64 record whenever its locator stands
        # before the end record, marked or not: so does this check.
        if locator >= 0 and tail[locator : locator + 4] == b"PK\x06\x07":
            (offset,) = struct.unpack("<Q", tail[locator + 8 : locator + 16])
            if offset > size - 56:
                raise GedcomError("bad_zip", "The ZIP file cannot be read")
            handle.seek(offset)
            record = handle.read(56)
            if len(record) < 56 or record[:4] != b"PK\x06\x06":
                raise GedcomError("bad_zip", "The ZIP file cannot be read")
            entries64, directory64 = struct.unpack("<QQ", record[32:48])
            entries, directory = max(entries, entries64), max(directory, directory64)
        elif marked:
            raise GedcomError("bad_zip", "The ZIP file cannot be read")
    if entries > max_entries or directory > max_entries * _DIRECTORY_PER_ENTRY:
        raise GedcomError("zip_too_many_entries", "The ZIP holds more files than allowed")


def _open_zip(path: Path, max_entries: int) -> tuple[zipfile.ZipFile, list[zipfile.ZipInfo]]:
    _check_directory(path, max_entries)
    try:
        archive = zipfile.ZipFile(path)
    except _ZIP_ERRORS as error:
        raise GedcomError("bad_zip", "The ZIP file cannot be read") from error
    infos = archive.infolist()
    if len(infos) > max_entries:
        archive.close()
        raise GedcomError("zip_too_many_entries", "The ZIP holds more files than allowed")
    return archive, infos


def _is_gedcom(name: str) -> bool:
    base = posixpath.basename(name)
    return (
        name.lower().endswith(_GEDCOM_SUFFIXES)
        and not name.startswith("__MACOSX/")
        and not base.startswith("._")
    )


def open_package(path: Path, limits: PackageLimits = PackageLimits()) -> tuple[Package, bytes]:  # noqa: B008
    """The package and the GEDCOM file's bytes. Raises ``GedcomError``."""

    with path.open("rb") as handle:
        magic = handle.read(4)
    if magic != _ZIP_MAGIC:
        size = path.stat().st_size
        if size > limits.max_gedcom_bytes:
            raise GedcomError("gedcom_too_large", "The GEDCOM file is larger than allowed")
        data = path.read_bytes()
        return Package(path, path.name, len(data), None, {}, {}), data
    archive, infos = _open_zip(path, limits.max_entries)
    try:
        files = [info for info in infos if not info.is_dir()]
        gedcoms = [info for info in files if _is_gedcom(info.filename)]
        if not gedcoms:
            raise GedcomError("zip_without_gedcom", "The ZIP holds no .ged file")
        depth = min(info.filename.count("/") for info in gedcoms)
        top = [info for info in gedcoms if info.filename.count("/") == depth]
        if len(top) > 1:
            names = ", ".join(posixpath.basename(info.filename) for info in top[:3])
            raise GedcomError("zip_several_gedcoms", f"The ZIP holds several GEDCOM files: {names}")
        gedcom = top[0]
        try:
            if gedcom.flag_bits & 0x1:
                raise MemberUnreadable("encrypted")
            data = _read_capped(archive, gedcom, limits.max_gedcom_bytes)
        except MemberUnreadable as error:
            if str(error) == "too_large":
                raise GedcomError(
                    "gedcom_too_large", "The GEDCOM file is larger than allowed"
                ) from error
            raise GedcomError("bad_zip", "The GEDCOM file in the ZIP cannot be read") from error
        members, by_name, tails = _index(files, gedcom)
        package = Package(
            path, posixpath.basename(gedcom.filename), len(data), archive, members, by_name, tails
        )
        return package, data
    except BaseException:
        archive.close()
        raise


def _index(files: list[zipfile.ZipInfo], skip: zipfile.ZipInfo | None = None):
    members: dict[str, zipfile.ZipInfo] = {}
    by_name: dict[str, list[zipfile.ZipInfo]] = {}
    tails: dict[str, list[zipfile.ZipInfo]] = {}
    for info in files:
        if info is skip or info.filename.startswith("__MACOSX/"):
            continue
        key = _fold(posixpath.normpath("/" + info.filename.replace("\\", "/")).lstrip("/"))
        if key in members:
            continue
        members[key] = info
        by_name.setdefault(posixpath.basename(key), []).append(info)
        parts = key.split("/")
        for start in range(max(0, len(parts) - _TAIL_SEGMENTS), len(parts) - 1):
            tails.setdefault("/".join(parts[start:]), []).append(info)
    return members, by_name, tails


def open_media_zip(path: Path, max_entries: int) -> Package:
    """A ZIP of media files for missing entries (no GEDCOM needed)."""

    archive, infos = _open_zip(path, max_entries)
    try:
        members, by_name, tails = _index([info for info in infos if not info.is_dir()])
    except BaseException:
        archive.close()
        raise
    return Package(path, "", 0, archive, members, by_name, tails)


@dataclass
class Read:
    package: Package
    # Its text is empty and ``parsed`` has no records: ``archive`` is what they became.
    decoded: encoding.Decoded
    parsed: lines.Parsed
    archive: mapping.Archive


def read(path: Path, override: str | None, limits: PackageLimits = PackageLimits()) -> Read:  # noqa: B008
    """Open, decode, parse and map an upload. Raises ``GedcomError``."""

    package, data = open_package(path, limits)
    try:
        text = encoding.Reader(data, override)
        del data
        # Counted first: refusing a file takes no memory for its lines.
        if (text.line_count() or 0) > limits.line_limits.max_lines:
            raise lines.too_many_lines(limits.line_limits)
        try:
            parsed = lines.parse(text.pieces(), limits.line_limits)
            decoded = text.result()
            del text
            has_header = any(record.tag == "HEAD" for record in parsed.records)
            archive = mapping.map_archive(parsed, consume=True)
        except RecursionError as error:
            raise GedcomError("too_deep", "The file nests too deeply") from error
        if not has_header and not (archive.people or archive.families):
            raise GedcomError("not_gedcom", "This is not a GEDCOM file")
        package.match(item.path for item in archive.media)
        return Read(package, decoded, parsed, archive)
    except BaseException:
        package.close()
        raise


__all__ = [
    "MemberUnreadable",
    "Package",
    "PackageLimits",
    "Read",
    "file_key",
    "open_package",
    "path_forms",
    "read",
]
