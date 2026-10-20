"""Media files an import pointed to but did not get, attached later.

Each entry keeps the file's original path and where it was shown. A file
uploaded for them is matched by its name (case-folded, without folders);
a ZIP is searched for each entry's path the way the import searched its
own upload. A matched file is checked and decoded like any media upload,
becomes one media item linked to every target of the entries it matches
that still exists, and those entries go. Files are written before the rows
commit and removed again if the commit fails.
"""

from __future__ import annotations

import posixpath
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import anyio
from inator_backend_kit import close_clean_read_transaction, uuid7
from inator_backend_kit.context import OperationContext
from inator_backend_kit.errors import ApplicationError
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.archive import store
from app.application.imports import package as packages
from app.application.imports.places import Resolver
from app.application.imports.preview import ACTIVE, is_active
from app.application.imports.writer import date_columns
from app.application.media import decode, reads
from app.application.media.cleanup import remove_stored, store_then_commit
from app.domain import dates
from app.domain.gedcom.lines import GedcomError
from app.domain.gedcom.mapping import PlaceRef
from app.ports.files import FileLimits, FileStore, Variant
from app.ports.persistence import UnitOfWorkFactory
from db.models import (
    Event,
    Family,
    GedcomImport,
    GedcomRecord,
    Media,
    MediaLink,
    MissingMedia,
    Person,
    Source,
)

LIST_LIMIT = 200
_TARGETS = {"person": Person, "event": Event, "source": Source, "family": Family}


def file_key(name: str | None) -> str:
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    return base.casefold()[:255]


async def list_missing(workspace: OperationContext, db: AsyncSession) -> dict:
    workspace_id = workspace.workspace_id
    rows = list(
        (
            await db.execute(
                select(MissingMedia)
                .where(MissingMedia.workspace_id == workspace_id)
                .order_by(MissingMedia.created_at, MissingMedia.id)
                .limit(LIST_LIMIT)
            )
        ).scalars()
    )
    total = (
        await db.execute(
            select(func.count())
            .select_from(MissingMedia)
            .where(MissingMedia.workspace_id == workspace_id)
        )
    ).scalar_one()
    return {
        "items": [
            {
                "id": row.id,
                "import_id": row.import_id,
                "path": row.path,
                "title": row.title,
                "reason": row.reason,
                "links": len(row.links or []),
            }
            for row in rows
        ],
        "total": total,
    }


async def _refuse_while_importing(db: AsyncSession, workspace_id: UUID) -> None:
    """409 while an import or undo of the archive is active, by the same rule
    as everywhere else (a job whose attempts ran out is not)."""

    jobs = (
        await db.execute(
            select(GedcomImport).where(
                GedcomImport.workspace_id == workspace_id, GedcomImport.status.in_(ACTIVE)
            )
        )
    ).scalars()
    if any(is_active(job) for job in jobs):
        raise errors.import_in_progress()


def _place(text: str | None) -> PlaceRef | None:
    """The place its record gave it (as the GEDCOM jurisdiction text)."""

    parts = [part.strip() for part in (text or "").split(",") if part.strip()]
    return PlaceRef(text=text, parts=parts[:16]) if parts and text else None


def _date(text: str | None) -> dates.GenealogicalDate | None:
    """The date the missing file's record gave it (as GEDCOM text)."""

    if not text:
        return None
    try:
        return dates.parse(text)
    except dates.DateError, ValueError:
        return None


def _prepare(data: bytes, kind: str) -> tuple[decode.Stored, str]:
    """The decoded file as ``kind`` (photo, scan, document), else as a document."""

    try:
        return decode.classify(data, kind), kind
    except ApplicationError:
        if kind == "document":
            raise
        return decode.classify(data, "document"), "document"


async def _attach(
    pairs: list[tuple[list[Entry], str, bytes]],
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    store_: FileStore,
    limits: FileLimits,
) -> tuple[int, list[str]]:
    """Each (entries, file name, bytes) becomes a media item with the entries' links."""

    workspace_id = workspace.workspace_id
    prepared = []
    refused: list[str] = []
    for entries, name, data in pairs:
        scan = all(link.get("target") == "source" for entry in entries for link in entry.links)
        # The kind its record gave it (``_KIND``), else by where it is shown.
        kept_kind = (entries[0].data or {}).get("kind")
        kind = kept_kind if kept_kind in ("photo", "scan", "document") else None
        kind = kind or ("scan" if scan else "photo")
        try:
            stored, kind = await anyio.to_thread.run_sync(_prepare, data, kind)
        except ApplicationError:
            refused.append(name)
            continue
        prepared.append((uuid7(), entries, name, data, stored, kind))
    if not prepared:
        return 0, refused
    files = {}
    for media_id, _entries, _name, data, stored, _kind in prepared:
        contents = {Variant.ORIGINAL: data}
        if stored.picture is not None:
            contents[Variant.THUMBNAIL] = stored.picture.thumbnail
            contents[Variant.PREVIEW] = stored.picture.preview
        files[media_id] = contents

    # Items whose entries were attached or removed meanwhile: their files
    # are written but get no row, so they go again after the commit.
    skipped: list[UUID] = []

    async def commit() -> int:
        skipped.clear()
        async with uow_factory() as uow:
            await store.lock_archive(db, workspace_id)
            # A running import still writes the entries' links: not now.
            await _refuse_while_importing(db, workspace_id)
            if await reads.count_media(db, workspace_id) + len(prepared) > limits.media_max:
                raise errors.media_limit(limits.media_max)
            attached = 0
            resolver = await Resolver.load(db, workspace_id, workspace.actor_id)
            for media_id, entries, name, data, stored, kind in prepared:
                ids = [entry.id for entry in entries]
                still = set(
                    (
                        await db.execute(
                            select(MissingMedia.id).where(
                                MissingMedia.workspace_id == workspace_id,
                                MissingMedia.id.in_(ids),
                            )
                        )
                    ).scalars()
                )
                alive = [entry for entry in entries if entry.id in still]
                if not alive:
                    skipped.append(media_id)
                    continue
                picture = stored.picture
                first = alive[0]
                title = first.title or posixpath.splitext(file_key(name))[0] or kind
                facts = first.data or {}
                place_id = await resolver.resolve(db, _place(facts.get("place")))
                db.add(
                    Media(
                        id=media_id,
                        workspace_id=workspace_id,
                        kind=kind,
                        title=title[:500],
                        file_name=decode.clean_name(name, kind),
                        content_type=stored.content_type,
                        size_bytes=len(data),
                        sha256=decode.sha256(data),
                        width=picture.width if picture else None,
                        height=picture.height if picture else None,
                        created_by_id=workspace.actor_id,
                        updated_by_id=workspace.actor_id,
                        description=facts.get("note"),
                        place_id=place_id,
                        **date_columns(_date(facts.get("date"))),
                    )
                )
                await db.flush()
                await _link(db, workspace_id, media_id, picture, alive)
                # The export finds the media's GEDCOM path and xref here.
                data_ = dict(first.data or {})
                db.add(
                    GedcomRecord(
                        workspace_id=workspace_id,
                        import_id=first.import_id,
                        kind="media",
                        record_id=media_id,
                        part_id=UUID(int=0),
                        xref=(data_.get("xref") or None),
                        data={k: v for k, v in data_.items() if k != "xref"} | {"path": first.path},
                    )
                )
                await db.execute(
                    delete(MissingMedia).where(MissingMedia.id.in_([e.id for e in alive])),
                    execution_options={"synchronize_session": False},
                )
                attached += 1
            await db.flush()
            await uow.commit()
            return attached

    attached = await store_then_commit(store_, workspace_id, files, commit)
    await remove_stored(store_, workspace_id, skipped)
    return attached, refused


async def _link(
    db: AsyncSession,
    workspace_id: UUID,
    media_id: UUID,
    picture: decode.Picture | None,
    entries: Iterable[Entry],
) -> None:
    seen: set[tuple[str, str]] = set()
    for entry in entries:
        for link in entry.links or []:
            target, target_id = link.get("target"), link.get("id")
            model = _TARGETS.get(target)
            if model is None or (target, target_id) in seen:
                continue
            seen.add((target, target_id))
            exists_ = (
                await db.execute(
                    select(model.id).where(
                        model.workspace_id == workspace_id, model.id == UUID(target_id)
                    )
                )
            ).scalar_one_or_none()
            if exists_ is None:
                continue
            column = f"{target}_id"
            position = (
                await db.execute(
                    select(func.count())
                    .select_from(MediaLink)
                    .where(getattr(MediaLink, column) == exists_)
                )
            ).scalar_one()
            region = {}
            crop = link.get("crop")
            if target == "person" and crop and picture is not None:
                top, left, height, width = crop
                x, y = left / picture.width, top / picture.height
                w = min(width / picture.width, 1 - x)
                h = min(height / picture.height, 1 - y)
                if 0 <= x < 1 and 0 <= y < 1 and w > 0 and h > 0:
                    region = {"region_x": x, "region_y": y, "region_w": w, "region_h": h}
            db.add(
                MediaLink(
                    workspace_id=workspace_id,
                    media_id=media_id,
                    position=position,
                    **{column: exists_},
                    **region,
                )
            )
    await db.flush()


@dataclass(frozen=True)
class Entry:
    """A missing entry as read before the read transaction closes."""

    id: UUID
    import_id: UUID
    path: str
    file_key: str
    title: str | None
    links: list
    data: dict | None


async def _entries(db: AsyncSession, workspace_id: UUID) -> list[Entry]:
    rows = (
        await db.execute(
            select(MissingMedia)
            .where(MissingMedia.workspace_id == workspace_id)
            .order_by(MissingMedia.created_at, MissingMedia.id)
        )
    ).scalars()
    return [
        Entry(
            row.id,
            row.import_id,
            row.path,
            row.file_key,
            row.title,
            list(row.links or []),
            row.data,
        )
        for row in rows
    ]


async def attach_file(
    name: str | None,
    data: bytes,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    store_: FileStore,
    limits: FileLimits,
) -> dict:
    """One uploaded file for the missing entries with its name."""

    await _refuse_while_importing(db, workspace.workspace_id)
    key = file_key(name)
    entries = [
        entry for entry in await _entries(db, workspace.workspace_id) if entry.file_key == key
    ]
    await close_clean_read_transaction(db)
    if not entries or not key:
        return {"attached": 0, "unmatched": [name or ""], "refused": []}
    attached, refused = await _attach(
        [(entries, name or key, data)], workspace, db, uow_factory, store_, limits
    )
    return {"attached": attached, "unmatched": [], "refused": refused}


def _match(package: packages.Package, entries: list[Entry]) -> tuple[dict, dict]:
    by_member: dict[str, list[Entry]] = {}
    members = {}
    for entry in entries:
        member = package.find(entry.path)
        if member is not None:
            by_member.setdefault(member.filename, []).append(entry)
            members[member.filename] = member
    return by_member, members


async def attach_zip(
    path: Path,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    store_: FileStore,
    limits: FileLimits,
    entries_max: int,
) -> dict:
    """A ZIP searched for every missing entry's path; one file per entry."""

    await _refuse_while_importing(db, workspace.workspace_id)
    entries = await _entries(db, workspace.workspace_id)
    await close_clean_read_transaction(db)
    try:
        package = await anyio.to_thread.run_sync(packages.open_media_zip, path, entries_max)
    except GedcomError as error:
        raise errors.import_unreadable(error.code, str(error), error.line) from error
    try:
        by_member, members = await anyio.to_thread.run_sync(_match, package, entries)
        attached = 0
        refused: list[str] = []
        names = sorted(by_member)
        # A few files at a time: each is held in memory until its commit.
        for start in range(0, len(names), 5):
            pairs = []
            for member_name in names[start : start + 5]:
                try:
                    data = await anyio.to_thread.run_sync(
                        package.read, members[member_name], limits.max_bytes
                    )
                except packages.MemberUnreadable:
                    refused.append(member_name)
                    continue
                pairs.append((by_member[member_name], member_name, data))
            done, failed = await _attach(pairs, workspace, db, uow_factory, store_, limits)
            attached += done
            refused += failed
        return {"attached": attached, "unmatched": [], "refused": refused}
    finally:
        package.close()


__all__ = ["attach_file", "attach_zip", "file_key", "list_missing"]
