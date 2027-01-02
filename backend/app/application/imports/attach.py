"""Files uploaded for the missing files of an import.

A file uploaded for them is matched by its name (case-folded, without folders), or goes to
the one entry it was uploaded for; a ZIP is searched for each entry's path the way the
import searched its own upload. Entries with the same path share one file. A name that fits
entries with different paths attaches nothing: the file is stored without links and waits
until a member says whose it is (``waiting``). A matched file is checked and decoded like any media upload, becomes one media item with everything the
import would have given it (``media_items``: links with their areas and kept lines, the
portraits, the place and date of its record) on every target of the entries it matches
that still exists, and those entries go. Files are written before the rows commit and
removed again if the commit fails.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from uuid import UUID
from zipfile import ZipInfo

import anyio
from inator_backend_kit import close_clean_read_transaction, uuid7
from inator_backend_kit.context import OperationContext
from inator_backend_kit.errors import ApplicationError
from inator_backend_kit.file_storage import CommitCheck
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.archive import store
from app.application.archive.missing_links import TARGETS, target_of
from app.application.imports import media_items
from app.application.imports import package as packages
from app.application.imports.places import Resolver
from app.application.imports.status import refuse_while_importing
from app.application.media import decode, reads
from app.application.media.cleanup import remove_stored, store_then_commit
from app.domain.gedcom.lines import GedcomError
from app.domain.gedcom.mapping import MediaRec, MediaRef, joined_lines
from app.ports.files import FileLimits, FileStore, Variant
from app.ports.persistence import UnitOfWorkFactory
from db.models import GedcomRecord, Media, MediaLink, MissingMedia, Portrait, utc_now

NO_PART = UUID(int=0)
# Files of a ZIP held in memory until their commit, for one ZIP at a time (``files_slot``).
ZIP_CHUNK = 5


@dataclass(frozen=True)
class Entry:
    """A missing entry as read before the read transaction closes."""

    id: UUID
    import_id: UUID
    path: str
    title: str | None
    form: str | None
    links: list[dict]
    data: dict | None

    @property
    def name(self) -> str:
        """What it is matched by, read from the path: rows written before kept another."""

        return packages.file_key(self.path)

    @property
    def path_key(self) -> str:
        return packages.path_key(self.path)

    @property
    def record(self) -> MediaRec:
        return media_items.record_of(self.path, self.title, self.form, self.data)


@dataclass(frozen=True)
class Square:
    """A portrait cut before the commit, for a link with this area that marks a main photo."""

    id: UUID
    crop: tuple | None
    portrait: tuple | None
    box: decode.Box


@dataclass(frozen=True)
class Upload:
    """A file on its way into the archive for these entries; one without entries waits for
    a choice under ``waiting_name``."""

    media_id: UUID
    entries: list[Entry]
    file: media_items.File
    squares: list[Square]

    @property
    def waiting_name(self) -> str | None:
        return None if self.entries else packages.file_key(self.file.name)


@dataclass
class Attached:
    """What became of the uploaded files."""

    attached: int = 0
    unmatched: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)
    # Stored without links: each fits several missing files.
    undecided: list[str] = field(default_factory=list)

    def add(self, other: Attached) -> None:
        self.attached += other.attached
        for name in ("unmatched", "refused", "undecided"):
            getattr(self, name).extend(getattr(other, name))

    def out(self) -> dict:
        return asdict(self)


async def read_entries(db: AsyncSession, workspace_id: UUID) -> list[Entry]:
    rows = (
        await db.execute(
            select(MissingMedia)
            .where(MissingMedia.workspace_id == workspace_id)
            .order_by(MissingMedia.created_at, MissingMedia.id)
        )
    ).scalars()
    return [
        Entry(row.id, row.import_id, row.path, row.title, row.form, list(row.links or []), row.data)
        for row in rows
    ]


def _joined_orig(first: dict, other: dict) -> dict:
    notes = joined_lines(first.get("note_ext", ()), other.get("note_ext", ()))
    return {**other, **first, **({"note_ext": notes} if notes else {})}


def sharing_path(entries: Iterable[Entry], chosen: Iterable[Entry]) -> list[Entry]:
    """The chosen entries and every other one with a path of theirs: one file for them."""

    paths = {entry.path_key for entry in chosen}
    return [entry for entry in entries if entry.path_key in paths]


def joined_record(entries: Sequence[Entry]) -> MediaRec:
    """What the entries' records said of the one file: the first's, and what only a later
    one says. Lines kept from another import stay out: their pointers read in that one."""

    first, *others = entries
    item = first.record
    for entry in others:
        other = entry.record
        notes = [note for note in (item.note, other.note) if note]
        same = entry.import_id == first.import_id
        item = replace(
            item,
            ext=joined_lines(item.ext, other.ext if same else ()),
            orig=_joined_orig(item.orig, other.orig if same else {}),
            title=item.title or other.title,
            note="\n\n".join(dict.fromkeys(notes)) or None,
            kind=item.kind or other.kind,
            date=item.date or other.date,
            place=item.place or other.place,
        )
    return item


def _open(name: str, data: bytes, entries: list[Entry]) -> media_items.File:
    if not entries:
        return media_items.open_file(name, data, None, scan=False)
    return media_items.open_file(name, data, joined_record(entries).kind, only_sources(entries))


def only_sources(entries: Iterable[Entry]) -> bool:
    return all(link.get("target") == "source" for entry in entries for link in entry.links)


def cut_squares(
    data: bytes, size: tuple[int, int] | None, entries: Iterable[Entry]
) -> tuple[list[Square], dict[UUID, dict[Variant, bytes]]]:
    """A portrait for each person's link that marks the file as their main photo."""

    squares: list[Square] = []
    files: dict[UUID, dict[Variant, bytes]] = {}
    for entry in entries if size is not None else ():
        for link in entry.links:
            if link.get("target") != "person" or not link.get("primary"):
                continue
            ref = media_items.ref_of(link)
            try:
                cut = media_items.portrait(data, ref, size)  # type: ignore[arg-type]
            except ApplicationError, OSError, ValueError:
                continue
            if cut is not None:
                square = Square(uuid7(), ref.crop, ref.portrait, cut[0])
                squares.append(square)
                files[square.id] = {Variant.PORTRAIT: cut[1]}
    return squares, files


async def _current(db: AsyncSession, workspace_id: UUID, entries: Iterable[Entry]) -> list[Entry]:
    """Those of the entries still there, with their links as they are now: a merge or a
    delete since they were read changed some."""

    listed = list(entries)
    rows = await db.execute(
        select(MissingMedia.id, MissingMedia.links).where(
            MissingMedia.workspace_id == workspace_id,
            MissingMedia.id.in_([entry.id for entry in listed]),
        )
    )
    links = {entry_id: list(found or []) for entry_id, found in rows}
    return [replace(entry, links=links[entry.id]) for entry in listed if entry.id in links]


async def give_place(
    db: AsyncSession, workspace_id: UUID, resolver: Resolver, item: MediaRec, import_id: UUID
) -> UUID | None:
    """The place its record gave it. Places made for it are the import's, as the run's are."""

    place_id = await resolver.resolve(db, item.place)
    for created in resolver.created:
        db.add(
            GedcomRecord(
                workspace_id=workspace_id,
                import_id=import_id,
                kind="place",
                record_id=created,
                part_id=NO_PART,
                data={"created": True},
            )
        )
    resolver.created.clear()
    # A place of the archive that had none got its coordinates: the undo takes them back. The
    # import may have given it some before, cleared since: its one row says the ones it has now.
    for filled, latitude, longitude in resolver.coordinated:
        row = await db.scalar(
            select(GedcomRecord).where(
                GedcomRecord.workspace_id == workspace_id,
                GedcomRecord.kind == "place",
                GedcomRecord.record_id == filled,
                GedcomRecord.part_id == import_id,
            )
        )
        if row is None:
            row = GedcomRecord(
                workspace_id=workspace_id,
                import_id=import_id,
                kind="place",
                record_id=filled,
                part_id=import_id,
            )
            db.add(row)
        row.data = {"coordinates": [latitude, longitude]}
        await db.flush()
    resolver.coordinated.clear()
    return place_id


async def link_entries(
    db: AsyncSession,
    workspace_id: UUID,
    media_id: UUID,
    item: MediaRec,
    size: tuple[int, int] | None,
    entries: list[Entry],
    squares: list[Square],
) -> set[UUID]:
    """Show the stored file with everything the entries were shown with that still exists,
    record what the export writes back, and forget the entries. The squares used."""

    import_of: dict[tuple[str, UUID], UUID] = {}
    found: list[tuple[tuple[str, UUID], MediaRef]] = []
    for entry in entries:
        for link in entry.links:
            pair = target_of(link)
            # Kept lines join only within one import: their pointers read in it.
            if pair is None or import_of.setdefault(pair, entry.import_id) != entry.import_id:
                continue
            found.append((pair, media_items.ref_of(link)))
    left = list(squares)
    used: set[UUID] = set()
    for (target, target_id), ref in media_items.one_per_target(found).items():
        model = TARGETS[target]
        exists = await db.scalar(
            select(model.id).where(model.workspace_id == workspace_id, model.id == target_id)
        )
        if exists is None:
            continue
        position = await db.scalar(
            select(func.count())
            .select_from(MediaLink)
            .where(getattr(MediaLink, f"{target}_id") == target_id)
        )
        # A photo that waited may have been linked by hand meanwhile: that link stays.
        link = await db.scalar(
            select(MediaLink).where(
                MediaLink.workspace_id == workspace_id,
                MediaLink.media_id == media_id,
                getattr(MediaLink, f"{target}_id") == target_id,
            )
        )
        if link is None:
            row = media_items.link_row(ref, media_id, target, target_id, position or 0, size)
            link = MediaLink(id=uuid7(), workspace_id=workspace_id, **row)
            db.add(link)
            await db.flush()
        kept = ref.data()
        if kept:
            db.add(
                GedcomRecord(
                    workspace_id=workspace_id,
                    import_id=import_of[(target, target_id)],
                    kind="media_link",
                    record_id=link.id,
                    part_id=NO_PART,
                    data=kept,
                )
            )
        square = next(
            (
                square
                for square in left
                if square.crop == ref.crop and square.portrait == ref.portrait
            ),
            None,
        )
        if target != "person" or not ref.primary or square is None:
            continue
        # A portrait chosen since, or cut from another main photo, stays.
        if await db.scalar(
            select(Portrait.id).where(
                Portrait.workspace_id == workspace_id, Portrait.person_id == target_id
            )
        ):
            continue
        left.remove(square)
        used.add(square.id)
        db.add(
            Portrait(
                id=square.id,
                workspace_id=workspace_id,
                **media_items.portrait_row(target_id, media_id, link.id, square.box),
            )
        )
        await db.flush()
    kept = item.data() or {}
    xref = item.xref
    if xref is not None and len(xref) > 64:
        kept = {**kept, "orig": {**item.orig, "xref": xref}}
        xref = None
    # The export finds the media's GEDCOM path and xref here. A photo that waited since its
    # import's ZIP has a row already: that it came with it.
    await db.execute(
        delete(GedcomRecord).where(
            GedcomRecord.workspace_id == workspace_id,
            GedcomRecord.kind == "media",
            GedcomRecord.record_id == media_id,
        ),
        execution_options={"synchronize_session": False},
    )
    db.add(
        GedcomRecord(
            workspace_id=workspace_id,
            import_id=entries[0].import_id,
            kind="media",
            record_id=media_id,
            part_id=NO_PART,
            xref=xref,
            data={**kept, **media_items.media_source(item)},
        )
    )
    await db.execute(
        delete(MissingMedia).where(
            MissingMedia.workspace_id == workspace_id,
            MissingMedia.id.in_([entry.id for entry in entries]),
        ),
        execution_options={"synchronize_session": False},
    )
    return used


async def store_waiting(db: AsyncSession, workspace: OperationContext, upload: Upload) -> bool:
    """Keep a file that waits for a choice, unless the same one waits already."""

    row = media_items.media_row(MediaRec(), upload.file, None)
    if await db.scalar(
        select(Media.id).where(
            Media.workspace_id == workspace.workspace_id,
            Media.waiting_name == upload.waiting_name,
            Media.sha256 == row["sha256"],
        )
    ):
        return False
    now = utc_now()
    db.add(
        Media(
            id=upload.media_id,
            workspace_id=workspace.workspace_id,
            **row,
            waiting_name=upload.waiting_name,
            created_by_id=workspace.actor_id,
            updated_by_id=workspace.actor_id,
            created_at=now,
            updated_at=now,
        )
    )
    await db.flush()
    return True


async def _attach(
    pairs: list[tuple[list[Entry], str, bytes]],
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    store_: FileStore,
    limits: FileLimits,
) -> Attached:
    """Each (entries, file name, bytes) becomes a media item with the entries' links, or
    without any one that waits for a choice."""

    workspace_id = workspace.workspace_id
    uploads: list[Upload] = []
    files: dict[UUID, dict[Variant, bytes]] = {}
    result = Attached()
    for entries, name, data in pairs:
        try:
            file = await anyio.to_thread.run_sync(_open, name, data, entries)
        except ApplicationError:
            result.refused.append(name)
            continue
        squares, square_files = await anyio.to_thread.run_sync(
            cut_squares, data, file.size, entries
        )
        upload = Upload(uuid7(), entries, file, squares)
        uploads.append(upload)
        files[upload.media_id] = decode.variants(data, file.stored)
        files.update(square_files)
    if not uploads:
        return result

    # Files written for rows that were not needed after all (an entry attached or removed
    # meanwhile, a portrait chosen since): they go again after the commit.
    unused: list[UUID] = []

    async def commit(check: CommitCheck) -> Attached:
        unused.clear()
        async with uow_factory() as uow:
            await store.lock_archive(db, workspace_id)
            # A running import still writes the entries' links: not now.
            await refuse_while_importing(db, workspace_id)
            if await reads.count_media(db, workspace_id) + len(uploads) > limits.media_max:
                raise errors.media_limit(limits.media_max)
            done = Attached()
            resolver = await Resolver.load(db, workspace_id, workspace.actor_id)
            for upload in uploads:
                if upload.waiting_name is not None:
                    done.undecided.append(upload.file.name)
                    if not await store_waiting(db, workspace, upload):
                        unused.append(upload.media_id)
                    continue
                squares = {square.id for square in upload.squares}
                alive = await _current(db, workspace_id, upload.entries)
                if not alive:
                    unused.extend([upload.media_id, *squares])
                    continue
                item = joined_record(alive)
                now = utc_now()
                resolver.stamp = now
                place_id = await give_place(db, workspace_id, resolver, item, alive[0].import_id)
                db.add(
                    Media(
                        id=upload.media_id,
                        workspace_id=workspace_id,
                        **media_items.media_row(item, upload.file, place_id),
                        created_by_id=workspace.actor_id,
                        updated_by_id=workspace.actor_id,
                        # One time for both: unedited until someone edits it
                        # (``imports.changes``).
                        created_at=now,
                        updated_at=now,
                    )
                )
                await db.flush()
                used = await link_entries(
                    db,
                    workspace_id,
                    upload.media_id,
                    item,
                    upload.file.size,
                    alive,
                    upload.squares,
                )
                unused.extend(squares - used)
                done.attached += 1
            await db.flush()
            await check.capture(db)
            await uow.commit()
            return done

    result.add(await store_then_commit(store_, workspace_id, files, commit, db, Media))
    await remove_stored(store_, workspace_id, unused)
    return result


async def _assigned_elsewhere(
    db: AsyncSession, workspace_id: UUID, entry: Entry, data: bytes
) -> bool:
    """A loose file may be a retry of an earlier choice, even in another import."""

    rows = await db.scalars(
        select(GedcomRecord.data)
        .join(Media, Media.id == GedcomRecord.record_id)
        .where(
            GedcomRecord.workspace_id == workspace_id,
            GedcomRecord.kind == "media",
            Media.workspace_id == workspace_id,
            Media.sha256 == decode.sha256(data),
        )
    )
    return any(
        packages.file_key(path) == entry.name and packages.path_key(path) != entry.path_key
        for row in rows
        if (path := (row or {}).get("path"))
    )


async def attach_file(
    name: str | None,
    data: bytes,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    store_: FileStore,
    limits: FileLimits,
    entry_id: UUID | None = None,
) -> dict:
    """One uploaded file: for the entry it was uploaded for, whatever it is called, else for
    the missing entries with its name."""

    waiting = await read_entries(db, workspace.workspace_id)
    await close_clean_read_transaction(db)
    if entry_id is not None:
        entries = [entry for entry in waiting if entry.id == entry_id]
        if not entries:
            raise errors.missing_media_not_found()
        entries = sharing_path(waiting, entries)
    else:
        key = packages.file_key(name)
        entries = [entry for entry in waiting if key and entry.name == key]
        if not entries:
            return Attached(unmatched=[name or ""]).out()
        if len({entry.path_key for entry in entries}) > 1 or await _assigned_elsewhere(
            db, workspace.workspace_id, entries[0], data
        ):
            entries = []
        await close_clean_read_transaction(db)
    done = await _attach(
        [(entries, name or "file", data)], workspace, db, uow_factory, store_, limits
    )
    return done.out()


async def _known_paths(db: AsyncSession, workspace_id: UUID, entries: list[Entry]) -> list[str]:
    """The paths the entries' imports got a file for: a member of a ZIP that is one of
    those is no other entry's."""

    rows = await db.execute(
        select(GedcomRecord.data).where(
            GedcomRecord.workspace_id == workspace_id,
            GedcomRecord.kind == "media",
            GedcomRecord.import_id.in_({entry.import_id for entry in entries}),
        )
    )
    return [path for (data,) in rows if (path := (data or {}).get("path"))]


async def _attach_members(
    package: packages.Package,
    chunk: list[tuple[list[Entry], ZipInfo]],
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    store_: FileStore,
    limits: FileLimits,
) -> Attached:
    """Read these members and attach them. A function of its own: what it read is let go
    before the next chunk waits for the slot."""

    done = Attached()
    pairs = []
    async with packages.files_slot():
        for entries, member in chunk:
            try:
                data = await anyio.to_thread.run_sync(package.read, member, limits.max_bytes)
            except packages.MemberUnreadable:
                done.refused.append(member.filename)
                continue
            pairs.append((entries, member.filename, data))
        done.add(await _attach(pairs, workspace, db, uow_factory, store_, limits))
    return done


async def attach_zip(
    path: Path,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    store_: FileStore,
    limits: FileLimits,
    entries_max: int,
) -> dict:
    """A ZIP searched for every missing entry's path; one file per path."""

    entries = await read_entries(db, workspace.workspace_id)
    known = await _known_paths(db, workspace.workspace_id, entries)
    await close_clean_read_transaction(db)
    try:
        package = await anyio.to_thread.run_sync(packages.open_media_zip, path, entries_max)
    except GedcomError as error:
        raise errors.import_unreadable(error.code, str(error), error.line) from error
    try:
        await anyio.to_thread.run_sync(package.match, [*known, *(entry.path for entry in entries)])
        wanted: dict[str, list[Entry]] = {}
        members = {member.filename: member for member in package.undecided}
        for entry in entries:
            member = package.find(entry.path)
            if member is not None:
                wanted.setdefault(member.filename, []).append(entry)
                members[member.filename] = member
        done = Attached()
        names = [*sorted(wanted), *(member.filename for member in package.undecided)]
        for start in range(0, len(names), ZIP_CHUNK):
            chunk = [
                (wanted.get(name, []), members[name]) for name in names[start : start + ZIP_CHUNK]
            ]
            done.add(
                await _attach_members(package, chunk, workspace, db, uow_factory, store_, limits)
            )
        return done.out()
    finally:
        package.close()


__all__ = [
    "Entry",
    "attach_file",
    "attach_zip",
    "cut_squares",
    "give_place",
    "joined_record",
    "link_entries",
    "only_sources",
    "read_entries",
    "sharing_path",
]
