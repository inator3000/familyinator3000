"""The global search's providers (backend kit ``inator_backend_kit.search``).

People, places and sources go through the queries behind ``GET /people``,
``GET /places`` and ``GET /sources``: the same words (any case, accents and
script: "Kovalenko" finds "Коваленко"), the same workspace filter. Of the
first matches in the list's own order, the closest titles come first; a row
the list found by another name, script or field ranks after them. Nothing is
stored.
"""

from __future__ import annotations

from collections.abc import Iterable
from urllib.parse import urlencode

from inator_backend_kit.context import OperationContext
from inator_backend_kit.search import (
    SearchHit,
    SearchRegistry,
    SearchRequest,
    SearchResult,
    title_score,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.people import queries as people_queries
from app.application.places import queries as place_queries
from app.application.sources import queries as source_queries
from app.contracts.people import PersonSort
from app.contracts.places import PlaceSort
from app.contracts.sources import SourceSort

# How many rows a list is asked for to pick the best few by title: the lists
# sort by name, the dialog wants the closest names first.
CANDIDATES = 40


def _score(text: str, title: str, others: Iterable[str] = ()) -> float:
    """The best of the title and the other names; a row the list matched by
    another field or script still scores, after every title match."""

    best = max((title_score(text, name) for name in (title, *others) if name), default=0.0)
    return best or title_score(text, title, other_field=True)


def _ranked(scored: list[tuple[float, SearchHit]], limit: int) -> list[SearchHit]:
    # sorted() is stable: equal scores keep the list's own (name) order.
    return [hit for _score_, hit in sorted(scored, key=lambda pair: -pair[0])][:limit]


def _more(path: str, text: str) -> str:
    return f"{path}?{urlencode({'q': text})}"


class PeopleProvider:
    key = "people"
    label = "People"
    roles = None

    async def search(
        self, request: SearchRequest, *, context: OperationContext, db: AsyncSession
    ) -> SearchResult | None:
        page = await people_queries.list_people(
            q=request.text,
            living=None,
            sex=None,
            conflicts=None,
            missing=None,
            sort=PersonSort.NAME,
            limit=CANDIDATES,
            cursor=None,
            workspace=context,
            db=db,
        )
        scored = []
        for person in page.items:
            score = _score(
                request.text, person.display_name, (name.display for name in person.other_names)
            )
            hit = SearchHit(
                id=str(person.id),
                title=person.display_name,
                url=f"/people/{person.id}",
                subtitle=", ".join(
                    part for part in (person.lifespan, person.city and person.city.name) if part
                )
                or None,
                icon="people",
                score=score,
            )
            scored.append((score, hit))
        return SearchResult(
            hits=_ranked(scored, request.limit),
            total=page.total,
            more_url=_more("/people", request.text),
        )


class PlacesProvider:
    key = "places"
    label = "Places"
    roles = None

    async def search(
        self, request: SearchRequest, *, context: OperationContext, db: AsyncSession
    ) -> SearchResult | None:
        page = await place_queries.list_places(
            q=request.text,
            type=None,
            sort=PlaceSort.NAME,
            limit=CANDIDATES,
            cursor=None,
            workspace=context,
            db=db,
        )
        scored = []
        for place in page.items:
            score = _score(request.text, place.name, place.other_names)
            hit = SearchHit(
                id=str(place.id),
                title=place.name,
                url=f"/places/{place.id}",
                subtitle=place.full_name if place.full_name != place.name else None,
                icon="places",
                score=score,
            )
            scored.append((score, hit))
        return SearchResult(
            hits=_ranked(scored, request.limit),
            total=page.total,
            more_url=_more("/places", request.text),
        )


class SourcesProvider:
    key = "sources"
    label = "Sources"
    roles = None

    async def search(
        self, request: SearchRequest, *, context: OperationContext, db: AsyncSession
    ) -> SearchResult | None:
        page = await source_queries.list_sources(
            q=request.text,
            kind=None,
            sort=SourceSort.TITLE,
            limit=CANDIDATES,
            cursor=None,
            workspace=context,
            db=db,
        )
        scored = []
        for source in page.items:
            score = _score(request.text, source.title)
            hit = SearchHit(
                id=str(source.id),
                title=source.title,
                url=f"/sources/{source.id}",
                subtitle=" · ".join(part for part in (source.label, source.author) if part),
                icon="sources",
                score=score,
            )
            scored.append((score, hit))
        return SearchResult(
            hits=_ranked(scored, request.limit),
            total=page.total,
            more_url=_more("/sources", request.text),
        )


registry = SearchRegistry([PeopleProvider(), PlacesProvider(), SourcesProvider()])
