"""Repositories, sources and citations.

Writers take the archive lock: source numbers ("S1", "S2", …) are handed
out in order, and a citation's target must not vanish while it is checked.
"""

from __future__ import annotations

from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.archive import edits, store
from app.application.archive.missing_links import forget_deleted
from app.application.sources import queries, writes
from app.contracts.sources import (
    CitationCreate,
    CitationDeletedOut,
    CitationOut,
    CitationPatch,
    RepositoryDeletedOut,
    RepositoryIn,
    RepositoryOut,
    RepositoryPatch,
    SourceCreate,
    SourceDeletedOut,
    SourceOut,
    SourcePatch,
)
from app.ports.persistence import UnitOfWorkFactory
from db.models import Citation, Source, utc_now

# -- repositories ----------------------------------------------------------------


async def create_repository(
    payload: RepositoryIn,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> RepositoryOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        repository = await writes.insert_repository(db, workspace_id, payload)
        result = RepositoryOut.model_validate(
            await queries.repository_page(db, workspace_id, repository.id)
        )
        await uow.commit()
        return result


async def update_repository(
    repository_id: UUID,
    payload: RepositoryPatch,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> RepositoryOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        repository = await writes.get_repository(db, workspace_id, repository_id)
        await edits.refuse_if_edited(db, repository, payload.seen_version, workspace.actor_id)
        writes.set_repository_fields(repository, payload.model_dump(exclude_unset=True))
        edits.mark_edited(repository, workspace.actor_id)
        await db.flush()
        result = RepositoryOut.model_validate(
            await queries.repository_page(db, workspace_id, repository_id)
        )
        await uow.commit()
        return result


async def delete_repository(
    repository_id: UUID,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> RepositoryDeletedOut:
    """Its sources stay, without a repository (their call numbers too)."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        repository = await writes.get_repository(db, workspace_id, repository_id)
        detached = (
            await db.execute(
                update(Source)
                .where(Source.workspace_id == workspace_id, Source.repository_id == repository.id)
                .values(
                    repository_id=None,
                    updated_at=utc_now(),
                    updated_by_id=workspace.actor_id,
                ),
                execution_options={"synchronize_session": False},
            )
        ).rowcount
        await db.delete(repository)
        await db.flush()
        await uow.commit()
        return RepositoryDeletedOut(ok=True, sources_detached=detached or 0)


# -- sources ---------------------------------------------------------------------


async def create_source(
    payload: SourceCreate,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> SourceOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        source = await writes.insert_source(db, workspace_id, payload)
        result = SourceOut.model_validate(await queries.source_page(db, workspace_id, source.id))
        await uow.commit()
        return result


async def update_source(
    source_id: UUID,
    payload: SourcePatch,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> SourceOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        source = await writes.get_source(db, workspace_id, source_id)
        await edits.refuse_if_edited(db, source, payload.seen_version, workspace.actor_id)
        await writes.apply_source(db, workspace_id, source, payload)
        edits.mark_edited(source, workspace.actor_id)
        await db.flush()
        result = SourceOut.model_validate(await queries.source_page(db, workspace_id, source_id))
        await uow.commit()
        return result


async def delete_source(
    source_id: UUID,
    with_citations: bool,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    expected_citations: int | None = None,
) -> SourceDeletedOut:
    """A cited source is refused (409) unless ``with_citations``; then its
    citations go with it — and only the ones the person confirmed: when
    ``expected_citations`` is given and the count differs, 409 as well."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        source = await writes.get_source(db, workspace_id, source_id)
        cited = list(
            (
                await db.execute(
                    select(Citation).where(
                        Citation.workspace_id == workspace_id, Citation.source_id == source.id
                    )
                )
            ).scalars()
        )
        if cited and not with_citations:
            raise errors.source_cited(len(cited))
        if with_citations and expected_citations is not None and expected_citations != len(cited):
            raise errors.source_cited(len(cited))
        touched: set[UUID] = set()
        for citation in cited:
            touched |= await writes.people_of(db, workspace_id, citation)
        await edits.mark_cited_edited(db, workspace_id, cited, workspace.actor_id)
        await db.execute(
            delete(Citation).where(
                Citation.workspace_id == workspace_id, Citation.source_id == source.id
            ),
            execution_options={"synchronize_session": False},
        )
        await db.delete(source)
        await forget_deleted(db, workspace_id)
        await store.touch_people(db, workspace_id, touched)
        await uow.commit()
        return SourceDeletedOut(ok=True, citations_deleted=len(cited))


# -- citations -------------------------------------------------------------------


async def create_citation(
    payload: CitationCreate,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> CitationOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        target = await writes.check_target(db, workspace_id, payload)
        source = await writes.resolve_source(db, workspace_id, payload.source_id, payload.source)
        citation = Citation(workspace_id=workspace_id, source_id=source.id, **target)
        writes.set_citation_fields(citation, payload.model_dump())
        db.add(citation)
        await db.flush()
        await edits.mark_cited_edited(db, workspace_id, [citation], workspace.actor_id)
        await store.touch_people(
            db, workspace_id, await writes.people_of(db, workspace_id, citation)
        )
        result = CitationOut.model_validate(
            await queries.citation_page(db, workspace_id, citation.id)
        )
        await uow.commit()
        return result


async def update_citation(
    citation_id: UUID,
    payload: CitationPatch,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> CitationOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        citation = await writes.get_citation(db, workspace_id, citation_id)
        fields = payload.model_dump(exclude_unset=True)
        if payload.source_id is not None:
            await writes.get_source(db, workspace_id, payload.source_id, "source_id")
            citation.source_id = payload.source_id
        writes.set_citation_fields(citation, fields)
        citation.updated_at = utc_now()
        await db.flush()
        await edits.mark_cited_edited(db, workspace_id, [citation], workspace.actor_id)
        await store.touch_people(
            db, workspace_id, await writes.people_of(db, workspace_id, citation)
        )
        result = CitationOut.model_validate(
            await queries.citation_page(db, workspace_id, citation_id)
        )
        await uow.commit()
        return result


async def delete_citation(
    citation_id: UUID,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> CitationDeletedOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        citation = await writes.get_citation(db, workspace_id, citation_id)
        people = await writes.people_of(db, workspace_id, citation)
        await edits.mark_cited_edited(db, workspace_id, [citation], workspace.actor_id)
        await db.delete(citation)
        await db.flush()
        await store.touch_people(db, workspace_id, people)
        await uow.commit()
        return CitationDeletedOut(ok=True)
