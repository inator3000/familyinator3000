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
import unicodedata
import weakref
import zipfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

import anyio

from app.domain.gedcom import encoding, lines, mapping
from app.domain.gedcom.lines import GedcomError
from app.ports.imports import ImportLimits

_ZIP_MAGIC = b"PK\x03\x04"
_GEDCOM_SUFFIXES = (".ged", ".gedcom")
_CHUNK = 1024 * 1024
_DRIVE = re.compile(r"^[a-zA-Z]:/")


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


_SLOTS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


@asynccontextmanager
async def read_slot() -> AsyncIterator[None]:
    """One parse at a time per process: a parsed file is held until its
    preview is stored or its import ends (a lock per event loop)."""

    loop = asyncio.get_running_loop()
    slot = _SLOTS.get(loop)
    if slot is None:
        slot = _SLOTS[loop] = anyio.Lock()
    async with slot:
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

    @property
    def is_zip(self) -> bool:
        return self.archive is not None

    def close(self) -> None:
        if self.archive is not None:
            self.archive.close()

    def find(self, file_path: str) -> zipfile.ZipInfo | None:
        """The member a GEDCOM ``FILE`` path names: the same relative path,
        else the longest matching tail, else a unique base name."""

        if not self.members:
            return None
        for candidate in _path_forms(file_path):
            member = self.members.get(candidate)
            if member is not None:
                return member
            parts = candidate.split("/")
            for start in range(1, len(parts) - 1):
                tail = "/".join(parts[start:])
                matches = [
                    member
                    for key, member in self.members.items()
                    if key == tail or key.endswith("/" + tail)
                ]
                if len(matches) == 1:
                    return matches[0]
            found = self.by_name.get(parts[-1], [])
            if len(found) == 1:
                return found[0]
        return None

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


def _path_forms(file_path: str) -> list[str]:
    forms = []
    for text in (file_path, unquote(file_path)):
        value = text.strip().replace("\\", "/")
        if value.lower().startswith("file://"):
            value = value[7:]
            if value.startswith("/") and _DRIVE.match(value[1:]):
                value = value[1:]
        value = _DRIVE.sub("", value)
        value = posixpath.normpath("/" + value).lstrip("/")
        if value and value != "." and (folded := _fold(value)) not in forms:
            forms.append(folded)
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
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as error:
        raise GedcomError("bad_zip", "The ZIP file cannot be read") from error
    try:
        infos = archive.infolist()
        if len(infos) > limits.max_entries:
            raise GedcomError("zip_too_many_entries", "The ZIP holds more files than allowed")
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
        members, by_name = _index(files, gedcom)
        package = Package(
            path, posixpath.basename(gedcom.filename), len(data), archive, members, by_name
        )
        return package, data
    except BaseException:
        archive.close()
        raise


def _index(files: list[zipfile.ZipInfo], skip: zipfile.ZipInfo | None = None):
    members: dict[str, zipfile.ZipInfo] = {}
    by_name: dict[str, list[zipfile.ZipInfo]] = {}
    for info in files:
        if info is skip or info.filename.startswith("__MACOSX/"):
            continue
        key = _fold(posixpath.normpath("/" + info.filename.replace("\\", "/")).lstrip("/"))
        members.setdefault(key, info)
        by_name.setdefault(posixpath.basename(key), []).append(info)
    return members, by_name


def open_media_zip(path: Path, max_entries: int) -> Package:
    """A ZIP of media files for missing entries (no GEDCOM needed)."""

    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as error:
        raise GedcomError("bad_zip", "The ZIP file cannot be read") from error
    try:
        infos = archive.infolist()
        if len(infos) > max_entries:
            raise GedcomError("zip_too_many_entries", "The ZIP holds more files than allowed")
        members, by_name = _index([info for info in infos if not info.is_dir()])
    except BaseException:
        archive.close()
        raise
    return Package(path, "", 0, archive, members, by_name)


@dataclass
class Read:
    package: Package
    decoded: encoding.Decoded
    parsed: lines.Parsed
    archive: mapping.Archive


def read(path: Path, override: str | None, limits: PackageLimits = PackageLimits()) -> Read:  # noqa: B008
    """Open, decode, parse and map an upload. Raises ``GedcomError``."""

    package, data = open_package(path, limits)
    try:
        decoded = encoding.decode(data, override)
        del data
        try:
            parsed = lines.parse(decoded.text, limits.line_limits)
            archive = mapping.map_archive(parsed)
        except RecursionError as error:
            raise GedcomError("too_deep", "The file nests too deeply") from error
        if not any(record.tag == "HEAD" for record in parsed.records) and not (
            archive.people or archive.families
        ):
            raise GedcomError("not_gedcom", "This is not a GEDCOM file")
        # The text lives on in the parsed lines; drop the copy.
        decoded = encoding.Decoded(
            "", decoded.encoding, decoded.declared, decoded.reason, decoded.replaced
        )
        return Read(package, decoded, parsed, archive)
    except BaseException:
        package.close()
        raise


__all__ = ["MemberUnreadable", "Package", "PackageLimits", "Read", "open_package", "read"]
