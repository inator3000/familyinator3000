from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime
from uuid import UUID

from inator_backend_kit.context import OperationContext
from inator_backend_kit.pagination import CursorCodec
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store, views
from app.application.archive.kinship import kinship_engine
from app.application.archive.suggestions import on_list, research_data
from app.application.archive.summaries import Snapshot, snapshot
from app.application.tree.cities import city
from app.contracts.people import PersonOut, PersonPageOut, PersonSort, ResearchList, Sex
from app.domain import names as name_rules

PERSON_CURSORS = {
    # Version 2: blood relatives and Home's partners, then relatives through a
    # marriage, then the unconnected (``KinshipEngine.closeness``); a version-1
    # cursor is refused.
    PersonSort.KIN: CursorCodec(
        namespace="familyinator.people",
        sort="kin",
        version=2,
        key_types=(int, int, str, str, UUID),
    ),
    PersonSort.NAME: CursorCodec(
        namespace="familyinator.people", sort="name", key_types=(str, str, UUID)
    ),
    PersonSort.BIRTH: CursorCodec(
        namespace="familyinator.people", sort="birth", key_types=(int, UUID)
    ),
    PersonSort.UPDATED: CursorCodec(
        namespace="familyinator.people", sort="updated_desc", key_types=(datetime, UUID)
    ),
}
# People without a birth date sort after everyone with one.
_NO_BIRTH = 2**62
# People with no connection to the Home person sort after everyone connected.
_UNCONNECTED = (2, 0)


async def get_person(person_id: UUID, workspace: OperationContext, db: AsyncSession) -> PersonOut:
    """A merged person's id answers with the survivor (its own ``id``)."""

    workspace_id = workspace.workspace_id
    person_id = await store.read_as(db, workspace_id, "person", person_id)
    return PersonOut.model_validate(await views.person_page(db, workspace_id, person_id))


def matches(snap: Snapshot, person_id: UUID, words: list[list[str]]) -> bool:
    """Every query word is in one name row, as written or transliterated."""

    for name in snap.names.get(person_id, []):
        if all(any(form in name.search_key for form in forms) for forms in words):
            return True
    return False


def missing_parents(snap: Snapshot, person_id: UUID) -> bool:
    return snap.graph.missing_parents(person_id)[1] > 0


def has_unsourced(summary: dict) -> bool:
    return bool(summary["unsourced_events"] or summary["unsourced_names"])


def _name_key(summary: dict, person_id: UUID) -> tuple:
    surname = name_rules.sort_key(summary["surname"])
    # Unknown surnames after the known ones.
    return (f"0{surname}" if surname else "1", name_rules.sort_key(summary["given"]), person_id)


def _sort_key(
    snap: Snapshot, person_id: UUID, sort: PersonSort, kin: dict[UUID, tuple[int, int]] | None
) -> tuple:
    summary = snap.summary(person_id)
    if sort is PersonSort.KIN:
        # Without a Home person everyone is at 0: the name order.
        closeness = (0, 0) if kin is None else kin.get(person_id, _UNCONNECTED)
        return (*closeness, *_name_key(summary, person_id))
    if sort is PersonSort.NAME:
        return _name_key(summary, person_id)
    if sort is PersonSort.BIRTH:
        birth = snap.birth_date(person_id)
        key = birth.sort_key if birth is not None and birth.sort_key is not None else _NO_BIRTH
        return (key, person_id)
    return (summary["updated_at"], person_id)


async def list_people(
    *,
    q: str | None,
    living: bool | None,
    sex: Sex | None,
    conflicts: bool | None,
    missing: bool | None,
    unsourced: bool | None = None,
    close: bool | None = None,
    research: ResearchList | None = None,
    sort: PersonSort,
    limit: int,
    cursor: str | None,
    workspace: OperationContext,
    db: AsyncSession,
    rank: Callable[[str, Sequence[str]], float] | None = None,
) -> PersonPageOut:
    """Search, filters and sorts need what every summary derives (living,
    conflicts), so the listing reads the workspace's archive and pages over
    it in Python; a cursor holds the last row's sort key.

    ``rank`` (the global search) scores each selected row by its title and other
    names; higher scores come first, ties in the list's own order, before the
    page is cut, so no match is lost past the first page. No cursor then."""

    codec = PERSON_CURSORS[sort]
    query = {
        "q": q,
        "living": living,
        "sex": sex.value if sex else None,
        "conflicts": conflicts,
        "missing_parents": missing,
        "unsourced": unsourced,
    }
    if close is not None:
        query["close"] = close
    if research is not None:
        query["research"] = research.value
    after = codec.decode(cursor, query=query) if cursor else None
    snap = await snapshot(db, workspace.workspace_id)
    # The caller's own Close family: the rows' heart, and the filter.
    mine = await store.close_person_ids(db, workspace.workspace_id, workspace.actor_id)
    data = None if research is None else await research_data(db, snap)
    kin = None
    if sort is PersonSort.KIN:
        home = await store.home_person_id(db, workspace.workspace_id, workspace.actor_id)
        if home is not None:
            engine = await kinship_engine(db, workspace.workspace_id, snap.rows)
            kin = engine.closeness(home)
    words = [name_rules.search_forms(word) for word in (q or "").split()]
    words = [forms for forms in words if forms]
    selected = []
    for person_id in snap.people:
        if words and not matches(snap, person_id, words):
            continue
        summary = snap.summary(person_id)
        if sex is not None and summary["sex"] != sex.value:
            continue
        if living is not None and summary["living"] != living:
            continue
        if conflicts is not None and summary["conflict"] != conflicts:
            continue
        if missing is not None and missing_parents(snap, person_id) != missing:
            continue
        if unsourced is not None and has_unsourced(summary) != unsourced:
            continue
        if close is not None and (person_id in mine) != close:
            continue
        if data is not None and research and not on_list(snap, data, person_id, research.value):
            continue
        selected.append((_sort_key(snap, person_id, sort, kin), person_id))
    descending = sort is PersonSort.UPDATED
    selected.sort(key=lambda item: _comparable(item[0]), reverse=descending)
    total = len(selected)
    if rank is not None:
        selected.sort(key=lambda item: -_rank_person(rank, snap.summary(item[1])))
    if after is not None:
        mark = _comparable(tuple(after))
        selected = [
            item
            for item in selected
            if (_comparable(item[0]) < mark if descending else _comparable(item[0]) > mark)
        ]
    page = selected[:limit]
    has_more = len(selected) > limit
    next_cursor = (
        codec.encode(*page[-1][0], query=query) if has_more and page and rank is None else None
    )
    return PersonPageOut.model_validate(
        {
            "items": [
                {
                    **snap.summary(person_id),
                    "city": city(snap, person_id),
                    "close": person_id in mine,
                }
                for _key, person_id in page
            ],
            "next_cursor": next_cursor,
            "has_more": has_more,
            "total": total,
        }
    )


def _rank_person(rank: Callable[[str, Sequence[str]], float], summary: dict) -> float:
    return rank(summary["display_name"], [name["display"] for name in summary["other_names"]])


def _comparable(key: tuple) -> tuple:
    return tuple(str(part) if isinstance(part, UUID) else part for part in key)
