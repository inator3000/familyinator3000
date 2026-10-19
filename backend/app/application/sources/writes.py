"""Writes of repositories, sources and citations shared by every command
(a citation list arrives with an event or a name, a new source with a
citation, a new repository with a source)."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from inator_backend_kit import workspace_owned_row_or_error
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.archive import store
from app.application.places import writes as place_writes
from app.contracts.sources import (
    CitationCreate,
    CitationItemIn,
    RepositoryIn,
    SourceCreate,
    SourcePatch,
)
from db.models import (
    Citation,
    EventParticipant,
    Family,
    FamilyChild,
    PersonName,
    Repository,
    Source,
    SourceCounter,
    utc_now,
)

_CITATION_FIELDS = ("page", "quality", "excerpt", "note")
_SOURCE_FIELDS = ("title", "kind", "author", "call_number", "place_text", "url", "note")
_REPOSITORY_FIELDS = ("name", "short_name", "address", "url", "note")


def _join(path: str, field: str) -> str:
    return f"{path}.{field}" if path else field


async def get_repository(
    db: AsyncSession, workspace_id: UUID, repository_id: UUID, path: str | None = None
) -> Repository:
    return await workspace_owned_row_or_error(
        db,
        Repository,
        repository_id,
        workspace_id,
        error_factory=lambda _detail: errors.repository_not_found(path),
        detail="Repository not found",
    )


async def get_source(
    db: AsyncSession, workspace_id: UUID, source_id: UUID, path: str | None = None
) -> Source:
    return await workspace_owned_row_or_error(
        db,
        Source,
        source_id,
        workspace_id,
        error_factory=lambda _detail: errors.source_not_found(path),
        detail="Source not found",
    )


async def get_citation(db: AsyncSession, workspace_id: UUID, citation_id: UUID) -> Citation:
    return await workspace_owned_row_or_error(
        db,
        Citation,
        citation_id,
        workspace_id,
        error_factory=lambda _detail: errors.citation_not_found(),
        detail="Citation not found",
    )


# -- repositories ----------------------------------------------------------------


def set_repository_fields(repository: Repository, fields: dict) -> None:
    for key in _REPOSITORY_FIELDS:
        if key in fields:
            setattr(repository, key, fields[key])


async def insert_repository(db: AsyncSession, workspace_id: UUID, payload: RepositoryIn):
    repository = Repository(workspace_id=workspace_id)
    set_repository_fields(repository, payload.model_dump())
    db.add(repository)
    await db.flush()
    return repository


# -- sources ---------------------------------------------------------------------


async def _next_number(db: AsyncSession, workspace_id: UUID) -> int:
    """The next "S" number; callers hold the archive lock."""

    counter = await db.get(SourceCounter, workspace_id)
    if counter is None:
        counter = SourceCounter(workspace_id=workspace_id, last_number=0)
        db.add(counter)
    counter.last_number += 1
    return counter.last_number


async def apply_source(
    db: AsyncSession,
    workspace_id: UUID,
    source: Source,
    payload: SourceCreate | SourcePatch,
    path: str = "",
) -> None:
    """Write the fields sent; a nested ``repository`` is made first."""

    fields = payload.model_dump(exclude_unset=True)
    for key in _SOURCE_FIELDS:
        if key in fields:
            value = getattr(payload, key)
            setattr(source, key, value.value if hasattr(value, "value") else value)
    if payload.repository is not None:
        repository = await insert_repository(db, workspace_id, payload.repository)
        source.repository_id = repository.id
    elif "repository_id" in fields:
        if payload.repository_id is not None:
            await get_repository(
                db, workspace_id, payload.repository_id, _join(path, "repository_id")
            )
        source.repository_id = payload.repository_id
    if "place_id" in fields:
        await place_writes.check_place(db, workspace_id, payload.place_id, _join(path, "place_id"))
        source.place_id = payload.place_id
    if "date" in fields:
        store.write_date(source, payload.date.value() if payload.date else None)  # type: ignore[arg-type]


async def insert_source(
    db: AsyncSession, workspace_id: UUID, payload: SourceCreate, path: str = ""
) -> Source:
    source = Source(workspace_id=workspace_id, kind=payload.kind.value, title=payload.title)
    source.number = await _next_number(db, workspace_id)
    await apply_source(db, workspace_id, source, payload, path)
    db.add(source)
    await db.flush()
    return source


async def resolve_source(
    db: AsyncSession,
    workspace_id: UUID,
    source_id: UUID | None,
    source: SourceCreate | None,
    path: str = "",
) -> Source:
    if source is not None:
        return await insert_source(db, workspace_id, source, _join(path, "source"))
    assert source_id is not None
    return await get_source(db, workspace_id, source_id, _join(path, "source_id"))


# -- citations -------------------------------------------------------------------


def set_citation_fields(citation: Citation, fields: dict) -> None:
    for key in _CITATION_FIELDS:
        if key in fields:
            value = fields[key]
            setattr(citation, key, value.value if hasattr(value, "value") else value)


async def check_target(db: AsyncSession, workspace_id: UUID, payload: CitationCreate) -> dict:
    """The target's columns once it is known to be of this workspace."""

    if payload.event_id is not None:
        await store.get_event(db, workspace_id, payload.event_id, "event_id")
        return {"event_id": payload.event_id}
    if payload.person_name_id is not None:
        found = (
            await db.execute(
                select(PersonName.id).where(
                    PersonName.workspace_id == workspace_id,
                    PersonName.id == payload.person_name_id,
                )
            )
        ).scalar_one_or_none()
        if found is None:
            raise errors.person_name_not_found("person_name_id")
        return {"person_name_id": payload.person_name_id}
    if payload.family_id is not None:
        await store.check_families(db, workspace_id, [(payload.family_id, "family_id")])
        if payload.child_id is not None:
            link = await db.get(FamilyChild, (payload.family_id, payload.child_id))
            if link is None or link.workspace_id != workspace_id:
                raise errors.child_not_found("child_id")
        return {"family_id": payload.family_id, "child_id": payload.child_id}
    await store.check_people(db, workspace_id, [(payload.person_id, "person_id")])
    return {"person_id": payload.person_id}


async def replace_citations(
    db: AsyncSession,
    workspace_id: UUID,
    items: Sequence[CitationItemIn],
    *,
    target: dict,
    path: str,
) -> None:
    """Make a fact's citations the list sent: items with an ``id`` of the
    fact's keep it, the others are new, those left out are deleted.
    ``target`` is the one column naming the fact."""

    current = {
        citation.id: citation
        for citation in (
            await db.execute(
                select(Citation)
                .where(
                    Citation.workspace_id == workspace_id,
                    *(getattr(Citation, key) == value for key, value in target.items()),
                )
                .execution_options(populate_existing=True)
            )
        ).scalars()
    }
    kept: set[UUID] = set()
    for index, item in enumerate(items):
        if item.id is not None and (item.id not in current or item.id in kept):
            raise errors.not_this_facts_citation(f"{path}[{index}].id")
        if item.id is not None:
            kept.add(item.id)
    for citation_id, citation in current.items():
        if citation_id not in kept:
            await db.delete(citation)
    for index, item in enumerate(items):
        source = await resolve_source(
            db, workspace_id, item.source_id, item.source, f"{path}[{index}]"
        )
        if item.id is not None:
            citation = current[item.id]
            if citation.source_id != source.id:
                citation.source_id = source.id
            citation.updated_at = utc_now()
        else:
            citation = Citation(workspace_id=workspace_id, source_id=source.id, **target)
            db.add(citation)
        set_citation_fields(citation, item.model_dump())
    await db.flush()


async def people_of(db: AsyncSession, workspace_id: UUID, citation: Citation) -> set[UUID]:
    """The people a citation is about (their ``updated_at`` moves with it)."""

    if citation.person_id is not None:
        return {citation.person_id}
    if citation.child_id is not None:
        return {citation.child_id}
    if citation.person_name_id is not None:
        person = (
            await db.execute(
                select(PersonName.person_id).where(
                    PersonName.workspace_id == workspace_id,
                    PersonName.id == citation.person_name_id,
                )
            )
        ).scalar_one_or_none()
        return {person} if person else set()
    if citation.family_id is not None:
        return await store.family_partner_ids(db, workspace_id, {citation.family_id})
    rows = await db.execute(
        select(EventParticipant.person_id, Family.partner1_id, Family.partner2_id)
        .outerjoin(
            Family,
            (Family.id == EventParticipant.family_id)
            & (Family.workspace_id == EventParticipant.workspace_id),
        )
        .where(
            EventParticipant.workspace_id == workspace_id,
            EventParticipant.event_id == citation.event_id,
            EventParticipant.role == "principal",
        )
    )
    return {pid for row in rows for pid in row if pid is not None}
