"""Repositories, the sources list, a source with what it shows, a citation."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from uuid import UUID

from inator_backend_kit.context import OperationContext
from inator_backend_kit.pagination import CursorCodec
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import clock
from app.application.archive import store, views
from app.application.archive.citations import (
    citation_out,
    load_citations,
    repository_ref,
    source_summary,
    target_kind,
)
from app.application.archive.places import load_places
from app.application.archive.summaries import name_display
from app.application.media import reads as media_reads
from app.application.sources import writes
from app.contracts.sources import (
    CitationOut,
    RepositoryListOut,
    RepositoryOut,
    SourceKind,
    SourceOut,
    SourcePageOut,
    SourceSort,
)
from app.domain import names as name_rules
from app.domain.graph import FamilyGraph
from db.models import Citation, EventParticipant, PersonName, Repository, Source

SOURCE_CURSORS = {
    SourceSort.TITLE: CursorCodec(
        namespace="familyinator.sources", sort="title", key_types=(str, UUID)
    ),
    SourceSort.RECENTLY_CITED: CursorCodec(
        namespace="familyinator.sources", sort="recently_cited", key_types=(int, UUID)
    ),
    SourceSort.MOST_CITED: CursorCodec(
        namespace="familyinator.sources", sort="most_cited", key_types=(int, str, UUID)
    ),
}
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


# -- who a citation is about -----------------------------------------------------


async def citation_people(
    db: AsyncSession, workspace_id: UUID, citations: Iterable[Citation], graph: FamilyGraph
) -> dict[UUID, list[UUID]]:
    """Per citation, the people it is about: an event's principals (a family
    principal's partners), a name's person, a family's partners, a link's
    child, the person."""

    citations = list(citations)
    event_ids = {c.event_id for c in citations if c.event_id is not None}
    name_ids = {c.person_name_id for c in citations if c.person_name_id is not None}
    principals: dict[UUID, list[UUID]] = defaultdict(list)
    if event_ids:
        for event_id, person_id, family_id in await db.execute(
            select(
                EventParticipant.event_id, EventParticipant.person_id, EventParticipant.family_id
            )
            .where(
                EventParticipant.workspace_id == workspace_id,
                EventParticipant.event_id.in_(event_ids),
                EventParticipant.role == "principal",
            )
            .order_by(EventParticipant.event_id, EventParticipant.position)
        ):
            if person_id is not None:
                principals[event_id].append(person_id)
            elif family_id in graph.families:
                principals[event_id].extend(graph.families[family_id].partners)
    owners: dict[UUID, UUID] = {}
    if name_ids:
        rows = await db.execute(
            select(PersonName.id, PersonName.person_id).where(
                PersonName.workspace_id == workspace_id, PersonName.id.in_(name_ids)
            )
        )
        owners = {name_id: person_id for name_id, person_id in rows}
    found: dict[UUID, list[UUID]] = {}
    for citation in citations:
        kind = target_kind(citation)
        if kind == "event":
            people = principals.get(citation.event_id, [])  # type: ignore[arg-type]
        elif kind == "name":
            owner = owners.get(citation.person_name_id)  # type: ignore[arg-type]
            people = [owner] if owner else []
        elif kind == "family":
            family = graph.families.get(citation.family_id)  # type: ignore[arg-type]
            people = list(family.partners) if family else []
        elif kind == "child":
            people = [citation.child_id]  # type: ignore[list-item]
        else:
            people = [citation.person_id]  # type: ignore[list-item]
        found[citation.id] = list(dict.fromkeys(people))
    return found


# -- repositories ----------------------------------------------------------------


async def _source_counts(db: AsyncSession, workspace_id: UUID) -> dict[UUID, int]:
    rows = await db.execute(
        select(Source.repository_id, func.count())
        .where(Source.workspace_id == workspace_id, Source.repository_id.is_not(None))
        .group_by(Source.repository_id)
    )
    return {repository_id: count for repository_id, count in rows}


def repository_out(repository: Repository, sources: int) -> dict:
    return {
        **repository_ref(repository),  # type: ignore[dict-item]
        "address": repository.address,
        "url": repository.url,
        "note": repository.note,
        "sources": sources,
        "created_at": repository.created_at,
        "updated_at": repository.updated_at,
        "version": repository.version,
    }


async def repository_page(db: AsyncSession, workspace_id: UUID, repository_id: UUID) -> dict:
    repository = await writes.get_repository(db, workspace_id, repository_id)
    counts = await _source_counts(db, workspace_id)
    return repository_out(repository, counts.get(repository.id, 0))


async def list_repositories(workspace: OperationContext, db: AsyncSession) -> RepositoryListOut:
    workspace_id = workspace.workspace_id
    counts = await _source_counts(db, workspace_id)
    repositories = (
        await db.execute(select(Repository).where(Repository.workspace_id == workspace_id))
    ).scalars()
    items = sorted(repositories, key=lambda r: (name_rules.sort_key(r.name), str(r.id)))
    return RepositoryListOut.model_validate(
        {"items": [repository_out(r, counts.get(r.id, 0)) for r in items]}
    )


async def get_repository(
    repository_id: UUID, workspace: OperationContext, db: AsyncSession
) -> RepositoryOut:
    return RepositoryOut.model_validate(
        await repository_page(db, workspace.workspace_id, repository_id)
    )


# -- sources ---------------------------------------------------------------------


def _search_key(source: Source, repository: Repository | None) -> str:
    return name_rules.search_key(
        (
            source.title,
            source.author,
            source.call_number,
            repository.name if repository else None,
            repository.short_name if repository else None,
        )
    )


def _sort_key(sort: SourceSort, source: Source, citations: list[Citation]) -> tuple:
    title = name_rules.sort_key(source.title)
    if sort is SourceSort.TITLE:
        return (title, source.id)
    if sort is SourceSort.MOST_CITED:
        return (-len(citations), title, source.id)
    last = max((citation.created_at for citation in citations), default=None)
    # Newest citation first; never cited after every cited one.
    rank = -int((last - _EPOCH).total_seconds() * 1_000_000) if last else 1
    return (rank, source.id)


def _comparable(key: tuple) -> tuple:
    return tuple(str(part) if isinstance(part, UUID) else part for part in key)


async def list_sources(
    *,
    q: str | None,
    kind: SourceKind | None,
    sort: SourceSort,
    limit: int,
    cursor: str | None,
    workspace: OperationContext,
    db: AsyncSession,
    rank: Callable[[str, Sequence[str]], float] | None = None,
) -> SourcePageOut:
    """Search, sorts by citation counts and the people each source is about
    need every citation, so the list pages over the workspace's sources in
    Python; a cursor holds the last row's sort key.

    ``rank`` (the global search) scores each selected row by its title and other
    names; higher scores come first, ties in the list's own order, before the
    page is cut, so no match is lost past the first page. No cursor then."""

    workspace_id = workspace.workspace_id
    codec = SOURCE_CURSORS[sort]
    query = {"q": q, "kind": kind.value if kind else None}
    after = codec.decode(cursor, query=query) if cursor else None
    rows = (
        await db.execute(
            select(Source, Repository)
            .outerjoin(
                Repository,
                (Repository.id == Source.repository_id)
                & (Repository.workspace_id == Source.workspace_id),
            )
            .where(Source.workspace_id == workspace_id)
        )
    ).all()
    citations: dict[UUID, list[Citation]] = defaultdict(list)
    every = list(
        (await db.execute(select(Citation).where(Citation.workspace_id == workspace_id))).scalars()
    )
    for citation in every:
        citations[citation.source_id].append(citation)
    words = [name_rules.search_forms(word) for word in (q or "").split()]
    words = [forms for forms in words if forms]
    selected = []
    for source, repository in rows:
        if kind is not None and source.kind != kind.value:
            continue
        if words:
            key = _search_key(source, repository)
            if not all(any(form in key for form in forms) for forms in words):
                continue
        selected.append(
            (_comparable(_sort_key(sort, source, citations[source.id])), source, repository)
        )
    selected.sort(key=lambda item: item[0])
    total = len(selected)
    if rank is not None:
        selected.sort(key=lambda item: -rank(item[1].title, ()))
    if after is not None:
        mark = _comparable(tuple(after))
        selected = [item for item in selected if item[0] > mark]
    page = selected[:limit]
    has_more = len(selected) > limit
    next_cursor = None
    if has_more and page and rank is None:
        last = page[-1]
        next_cursor = codec.encode(*_sort_key(sort, last[1], citations[last[1].id]), query=query)
    graph = (await store.load_graph(db, workspace_id)).graph
    places = await load_places(db, workspace_id, clock.today())
    people = await citation_people(
        db, workspace_id, (c for _k, s, _r in page for c in citations[s.id]), graph
    )
    items = []
    for _key, source, repository in page:
        about = {pid for c in citations[source.id] for pid in people.get(c.id, [])}
        items.append(source_summary(source, repository, citations[source.id], len(about), places))
    return SourcePageOut.model_validate(
        {"items": items, "next_cursor": next_cursor, "has_more": has_more, "total": total}
    )


async def source_page(db: AsyncSession, workspace_id: UUID, source_id: UUID) -> dict:
    """The source with what it shows: its citations by person."""

    source = await writes.get_source(db, workspace_id, source_id)
    repository = (
        await writes.get_repository(db, workspace_id, source.repository_id)
        if source.repository_id is not None
        else None
    )
    cited = await load_citations(db, workspace_id, source_ids={source_id})
    rows = await store.load_graph(db, workspace_id)
    people = await citation_people(db, workspace_id, (r.citation for r in cited.rows), rows.graph)
    direct = {pid for found in people.values() for pid in found}
    names = {
        name.id: name
        for name in (
            await db.execute(
                select(PersonName).where(
                    PersonName.workspace_id == workspace_id,
                    PersonName.id.in_(
                        {r.citation.person_name_id for r in cited.rows if r.citation.person_name_id}
                    ),
                )
            )
        ).scalars()
    }
    view = await views.load_view(
        db,
        workspace_id,
        person_ids=direct,
        family_ids={
            r.citation.family_id for r in cited.rows if r.citation.family_id in rows.graph.families
        },
        event_ids={r.citation.event_id for r in cited.rows if r.citation.event_id},
        rows=rows,
    )
    groups: dict[UUID, list[tuple[tuple, dict]]] = defaultdict(list)
    for row in cited.rows:
        citation = row.citation
        kind = target_kind(citation)
        if kind == "event":
            event = view.events[citation.event_id]  # type: ignore[index]
            label = views.fact_label_for_event(event)
            order: tuple = (0, *store.event_order(event))
        elif kind == "name":
            name = names[citation.person_name_id]  # type: ignore[index]
            label, order = f"Name · {name_display(name)}", (1, name.position)
        elif kind == "family":
            label = f"Family · {view.family_name(citation.family_id)}"  # type: ignore[arg-type]
            order = (2,)
        elif kind == "child":
            label = f"Child of {view.family_name(citation.family_id)}"  # type: ignore[arg-type]
            order = (3,)
        else:
            label, order = "Person", (4,)
        fact = {"citation": citation_out(row), "label": label}
        for person_id in people.get(citation.id, []):
            groups[person_id].append(((*order, citation.created_at, str(citation.id)), fact))
    snap = view.snap
    shows = [
        {
            "person_id": person_id,
            "display_name": snap.display_name(person_id),
            "lifespan": snap.summary(person_id)["lifespan"],
            "facts": [fact for _order, fact in sorted(facts, key=lambda item: item[0])],
        }
        for person_id, facts in groups.items()
    ]
    shows.sort(
        key=lambda item: (
            name_rules.sort_key(snap.summary(item["person_id"])["surname"]) or "￿",
            name_rules.sort_key(snap.summary(item["person_id"])["given"]),
            str(item["person_id"]),
        )
    )
    return {
        **source_summary(
            source, repository, [r.citation for r in cited.rows], len(groups), view.snap.places
        ),
        "place_text": source.place_text,
        "url": source.url,
        "note": source.note,
        "shows": shows,
        "media": (
            await media_reads.load_refs(db, workspace_id, view.snap.places, source_ids={source.id})
        ).of("source", source.id),
        "created_at": source.created_at,
        "version": source.version,
    }


async def get_source(source_id: UUID, workspace: OperationContext, db: AsyncSession) -> SourceOut:
    return SourceOut.model_validate(await source_page(db, workspace.workspace_id, source_id))


async def citation_page(db: AsyncSession, workspace_id: UUID, citation_id: UUID) -> dict:
    await writes.get_citation(db, workspace_id, citation_id)
    found = await load_citations(db, workspace_id, citation_ids={citation_id})
    return citation_out(found.rows[0])


async def get_citation(
    citation_id: UUID, workspace: OperationContext, db: AsyncSession
) -> CitationOut:
    return CitationOut.model_validate(await citation_page(db, workspace.workspace_id, citation_id))
