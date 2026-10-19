"""Reading citations and presenting them, and the proof state of a fact.

``CitedTargets`` is what every summary needs (which facts have a citation at
all); ``CitationRows`` is the full citations a page shows, with their sources.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive.places import PlaceIndex
from app.application.archive.presenters import date_out
from app.application.archive.store import event_date
from db.models import Citation, Repository, Source


def proof_state(*, conflicting: bool, cited: bool) -> str:
    """The one rule of every screen: a conflict beats a citation."""

    if conflicting:
        return "conflicting"
    return "confirmed" if cited else "unconfirmed"


def target_kind(citation: Citation) -> str:
    if citation.event_id is not None:
        return "event"
    if citation.person_name_id is not None:
        return "name"
    if citation.family_id is not None:
        return "child" if citation.child_id is not None else "family"
    return "person"


# -- which facts are cited -------------------------------------------------------


@dataclass
class CitedTargets:
    events: set[UUID] = field(default_factory=set)
    names: set[UUID] = field(default_factory=set)
    families: set[UUID] = field(default_factory=set)
    links: set[tuple[UUID, UUID]] = field(default_factory=set)
    people: set[UUID] = field(default_factory=set)


async def load_cited(db: AsyncSession, workspace_id: UUID) -> CitedTargets:
    cited = CitedTargets()
    rows = await db.execute(
        select(
            Citation.event_id,
            Citation.person_name_id,
            Citation.family_id,
            Citation.child_id,
            Citation.person_id,
        ).where(Citation.workspace_id == workspace_id)
    )
    for event_id, name_id, family_id, child_id, person_id in rows:
        if event_id is not None:
            cited.events.add(event_id)
        elif name_id is not None:
            cited.names.add(name_id)
        elif family_id is not None and child_id is not None:
            cited.links.add((family_id, child_id))
        elif family_id is not None:
            cited.families.add(family_id)
        elif person_id is not None:
            cited.people.add(person_id)
    return cited


# -- full citations ----------------------------------------------------------------


@dataclass(frozen=True)
class CitationRow:
    citation: Citation
    source: Source
    repository: Repository | None


def source_label(source: Source) -> str:
    return f"S{source.number}"


def repository_ref(repository: Repository | None) -> dict | None:
    if repository is None:
        return None
    return {"id": repository.id, "name": repository.name, "short_name": repository.short_name}


def source_ref(source: Source, repository: Repository | None) -> dict:
    return {
        "id": source.id,
        "number": source.number,
        "label": source_label(source),
        "title": source.title,
        "kind": source.kind,
        "call_number": source.call_number,
        "repository": repository_ref(repository),
    }


def citation_out(row: CitationRow) -> dict:
    citation = row.citation
    return {
        "id": citation.id,
        "source": source_ref(row.source, row.repository),
        "page": citation.page,
        "quality": citation.quality,
        "excerpt": citation.excerpt,
        "note": citation.note,
        "target": {
            "kind": target_kind(citation),
            "event_id": citation.event_id,
            "person_name_id": citation.person_name_id,
            "family_id": citation.family_id,
            "child_id": citation.child_id,
            "person_id": citation.person_id,
        },
        "created_at": citation.created_at,
        "updated_at": citation.updated_at,
    }


class CitationRows:
    """Loaded citations by target, each list oldest first."""

    def __init__(self, rows: Iterable[CitationRow] = ()) -> None:
        self.rows = list(rows)
        self._by: dict[tuple, list[CitationRow]] = defaultdict(list)
        for row in self.rows:
            citation = row.citation
            kind = target_kind(citation)
            key = {
                "event": citation.event_id,
                "name": citation.person_name_id,
                "family": citation.family_id,
                "child": (citation.family_id, citation.child_id),
                "person": citation.person_id,
            }[kind]
            self._by[(kind, key)].append(row)

    def rows_for(self, kind: str, key: object) -> list[CitationRow]:
        return self._by.get((kind, key), [])

    def out(self, kind: str, key: object) -> list[dict]:
        return [citation_out(row) for row in self.rows_for(kind, key)]

    def event(self, event_id: UUID) -> list[dict]:
        return self.out("event", event_id)

    def name(self, name_id: UUID) -> list[dict]:
        return self.out("name", name_id)

    def family(self, family_id: UUID) -> list[dict]:
        return self.out("family", family_id)

    def link(self, family_id: UUID, child_id: UUID) -> list[dict]:
        return self.out("child", (family_id, child_id))

    def person(self, person_id: UUID) -> list[dict]:
        return self.out("person", person_id)


def _citation_statement(workspace_id: UUID):
    return (
        select(Citation, Source, Repository)
        .join(
            Source,
            (Source.id == Citation.source_id) & (Source.workspace_id == Citation.workspace_id),
        )
        .outerjoin(
            Repository,
            (Repository.id == Source.repository_id)
            & (Repository.workspace_id == Source.workspace_id),
        )
        .where(Citation.workspace_id == workspace_id)
        .order_by(Citation.created_at, Citation.id)
        .execution_options(populate_existing=True)
    )


async def load_citations(
    db: AsyncSession,
    workspace_id: UUID,
    *,
    event_ids: Iterable[UUID] = (),
    name_ids: Iterable[UUID] = (),
    family_ids: Iterable[UUID] = (),
    person_ids: Iterable[UUID] = (),
    source_ids: Iterable[UUID] = (),
    citation_ids: Iterable[UUID] = (),
) -> CitationRows:
    """Citations on these events, names, families (and their child links)
    and people, or of these sources."""

    conditions = []
    for column, ids in (
        (Citation.event_id, event_ids),
        (Citation.person_name_id, name_ids),
        (Citation.family_id, family_ids),
        (Citation.person_id, person_ids),
        (Citation.source_id, source_ids),
        (Citation.id, citation_ids),
    ):
        wanted = set(ids)
        if wanted:
            conditions.append(column.in_(wanted))
    if not conditions:
        return CitationRows()
    rows = await db.execute(_citation_statement(workspace_id).where(or_(*conditions)))
    return CitationRows(CitationRow(*row) for row in rows)


def source_summary(
    source: Source,
    repository: Repository | None,
    citations: list[Citation],
    people: int,
    places: PlaceIndex,
) -> dict:
    return {
        **source_ref(source, repository),
        "author": source.author,
        "date": date_out(event_date(source)),  # type: ignore[arg-type]
        "place": places.of(source),
        "citations": len(citations),
        "people": people,
        "last_cited_at": max((citation.created_at for citation in citations), default=None),
        "updated_at": source.updated_at,
    }
