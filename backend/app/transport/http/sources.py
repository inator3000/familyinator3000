from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from inator_backend_kit.context import OperationContext
from inator_backend_kit.dependency_error_responses import cursor_error_responses
from inator_backend_kit.http_error_responses import application_error_responses
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.sources import commands, queries
from app.contracts.sources import (
    CitationCreate,
    CitationDeletedOut,
    CitationOut,
    CitationPatch,
    RepositoryDeletedOut,
    RepositoryIn,
    RepositoryListOut,
    RepositoryOut,
    RepositoryPatch,
    SourceCreate,
    SourceDeletedOut,
    SourceKind,
    SourceOut,
    SourcePageOut,
    SourcePatch,
    SourceSort,
)
from app.transport.dependencies import get_db, get_family_context, mutation_uow_factory
from app.transport.http_errors import APPLICATION_ERROR_CATALOG

router = APIRouter(tags=["sources"])


def _errors(*codes: str) -> dict:
    return application_error_responses(APPLICATION_ERROR_CATALOG, *codes)


# -- repositories ----------------------------------------------------------------


@router.get("/repositories", response_model=RepositoryListOut)
async def list_repositories(
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.list_repositories(workspace=workspace, db=db)


@router.post("/repositories", response_model=RepositoryOut, status_code=201)
async def create_repository(
    payload: RepositoryIn,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.create_repository(
        payload=payload, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.get(
    "/repositories/{repository_id}",
    response_model=RepositoryOut,
    responses=_errors(errors.REPOSITORY_NOT_FOUND),
)
async def get_repository(
    repository_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.get_repository(repository_id=repository_id, workspace=workspace, db=db)


@router.patch(
    "/repositories/{repository_id}",
    response_model=RepositoryOut,
    responses=_errors(errors.RECORD_CHANGED, errors.REPOSITORY_NOT_FOUND),
)
async def update_repository(
    repository_id: UUID,
    payload: RepositoryPatch,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.update_repository(
        repository_id=repository_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


@router.delete(
    "/repositories/{repository_id}",
    response_model=RepositoryDeletedOut,
    responses=_errors(errors.REPOSITORY_NOT_FOUND),
)
async def delete_repository(
    repository_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Its sources stay, without a repository."""

    return await commands.delete_repository(
        repository_id=repository_id,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


# -- sources ---------------------------------------------------------------------


@router.get("/sources", response_model=SourcePageOut, responses=cursor_error_responses())
async def list_sources(
    q: str | None = Query(
        default=None,
        max_length=200,
        description="Words found in the title, author, call number or repository, any case, "
        "accents and script",
    ),
    kind: SourceKind | None = None,
    sort: SourceSort = Query(
        default=SourceSort.TITLE,
        description="title; recently_cited: newest citation first, never cited last; "
        "most_cited: most citations first",
    ),
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = Query(default=None, max_length=2048),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.list_sources(
        q=q, kind=kind, sort=sort, limit=limit, cursor=cursor, workspace=workspace, db=db
    )


@router.post(
    "/sources",
    response_model=SourceOut,
    status_code=201,
    responses=_errors(errors.REPOSITORY_NOT_FOUND, errors.PLACE_NOT_FOUND),
)
async def create_source(
    payload: SourceCreate,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Numbered S1, S2, … in the order sources are made."""

    return await commands.create_source(
        payload=payload, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.get(
    "/sources/{source_id}", response_model=SourceOut, responses=_errors(errors.SOURCE_NOT_FOUND)
)
async def get_source(
    source_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.get_source(source_id=source_id, workspace=workspace, db=db)


@router.patch(
    "/sources/{source_id}",
    response_model=SourceOut,
    responses=_errors(
        errors.RECORD_CHANGED,
        errors.SOURCE_NOT_FOUND,
        errors.REPOSITORY_NOT_FOUND,
        errors.PLACE_NOT_FOUND,
    ),
)
async def update_source(
    source_id: UUID,
    payload: SourcePatch,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.update_source(
        source_id=source_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


@router.delete(
    "/sources/{source_id}",
    response_model=SourceDeletedOut,
    responses=_errors(errors.SOURCE_NOT_FOUND, errors.SOURCE_CITED),
)
async def delete_source(
    source_id: UUID,
    with_citations: bool = Query(
        default=False, description="Also delete its citations; without it a cited source is 409"
    ),
    citations: int | None = Query(
        default=None,
        ge=0,
        le=1_000_000,
        description="With with_citations: how many citations the confirm named. Another count "
        "at delete time (cited or uncited since) is 409 source.cited with the current count",
    ),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.delete_source(
        source_id=source_id,
        with_citations=with_citations,
        expected_citations=citations,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


# -- citations -------------------------------------------------------------------


@router.post(
    "/citations",
    response_model=CitationOut,
    status_code=201,
    responses=_errors(
        errors.SOURCE_NOT_FOUND,
        errors.REPOSITORY_NOT_FOUND,
        errors.PLACE_NOT_FOUND,
        errors.EVENT_NOT_FOUND,
        errors.PERSON_NAME_NOT_FOUND,
        errors.FAMILY_NOT_FOUND,
        errors.CHILD_NOT_FOUND,
        errors.PERSON_NOT_FOUND,
    ),
)
async def create_citation(
    payload: CitationCreate,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.create_citation(
        payload=payload, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.get(
    "/citations/{citation_id}",
    response_model=CitationOut,
    responses=_errors(errors.CITATION_NOT_FOUND),
)
async def get_citation(
    citation_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.get_citation(citation_id=citation_id, workspace=workspace, db=db)


@router.patch(
    "/citations/{citation_id}",
    response_model=CitationOut,
    responses=_errors(errors.CITATION_NOT_FOUND, errors.SOURCE_NOT_FOUND),
)
async def update_citation(
    citation_id: UUID,
    payload: CitationPatch,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.update_citation(
        citation_id=citation_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


@router.delete(
    "/citations/{citation_id}",
    response_model=CitationDeletedOut,
    responses=_errors(errors.CITATION_NOT_FOUND),
)
async def delete_citation(
    citation_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.delete_citation(
        citation_id=citation_id, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )
