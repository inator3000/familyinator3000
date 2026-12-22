"""Two people editing one record: whose save came first, and what counts as a change.

Every record with an edit form has a ``version``: it moves when something the form shows
changes, whoever changed it and through whichever command. The form sends the version it
was opened with (``seen_version``); a save on another one is refused with backend-kit's
409 ``record_changed``, which says who changed the record and when. A client that sends no
version is never refused.

For most records the version is ``updated_at``. A person's and a family's ``updated_at``
also moves with their events, relatives and photos (lists of recent changes go by it), and
a form open on their names overwrites none of that; a place's stays when an import fills in
its coordinates or an undo clears them, and a photo's when the missing file it is for fills
it in (``imports.changes`` reads it to tell hand edits). The version of these is ``edited_at`` (``db.models.FormVersioned``).

The callers hold the archive lock (``store.lock_archive``) before they compare.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any
from uuid import UUID

from inator_backend_kit.edit_conflicts import mark_changed, refuse_if_changed
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import (
    Citation,
    Event,
    Family,
    FormVersioned,
    Person,
    PersonName,
    User,
    utc_now,
)


class _FormEdit:
    """A record's ``edited_*`` under the names the kit's helpers read."""

    def __init__(self, row: FormVersioned) -> None:
        self._row = row

    @property
    def updated_at(self) -> datetime:
        return self._row.edited_at

    @updated_at.setter
    def updated_at(self, moment: datetime) -> None:
        self._row.edited_at = moment

    @property
    def updated_by_id(self) -> UUID | None:
        return self._row.edited_by_id

    @updated_by_id.setter
    def updated_by_id(self, actor_id: UUID | None) -> None:
        self._row.edited_by_id = actor_id


def _mark(row: Any) -> Any:
    return _FormEdit(row) if isinstance(row, FormVersioned) else row


async def refuse_if_edited(
    db: AsyncSession, row: Any, seen: datetime | None, actor_id: UUID
) -> None:
    """409 ``record_changed`` when ``row`` is not at the version the form was opened with."""

    await refuse_if_changed(db, _mark(row), seen, actor_id=actor_id, user_model=User)


def mark_filled(row: FormVersioned, actor_id: UUID) -> None:
    """What the form shows was filled in from an import: a new version, no edit by hand."""

    mark_changed(_mark(row), actor_id)


def mark_edited(row: Any, actor_id: UUID) -> None:
    """An edit of what the record's form shows: a new version, by this account."""

    mark_changed(_mark(row), actor_id)
    if isinstance(row, FormVersioned):
        row.updated_at = utc_now()


def edit_values(model: Any, actor_id: UUID) -> dict[str, Any]:
    """``mark_edited`` for a bulk UPDATE of a record: the columns its version goes by."""

    now = utc_now()
    values: dict[str, Any] = {"updated_at": now, "updated_by_id": actor_id}
    if issubclass(model, FormVersioned):
        values |= {"edited_at": now, "edited_by_id": actor_id}
    return values


async def mark_rows_edited(
    db: AsyncSession, workspace_id: UUID, model: Any, ids: Iterable[UUID | None], actor_id: UUID
) -> None:
    """``mark_edited`` for rows changed from elsewhere (a merge, a deleted relative)."""

    wanted = {row_id for row_id in ids if row_id is not None}
    if not wanted:
        return
    await db.execute(
        update(model)
        .where(model.workspace_id == workspace_id, model.id.in_(wanted))
        .values(edit_values(model, actor_id)),
        execution_options={"synchronize_session": False},
    )


async def mark_cited_edited(
    db: AsyncSession, workspace_id: UUID, citations: Iterable[Citation], actor_id: UUID
) -> None:
    """The records whose forms list these citations: an event, the person of a name, the
    family of a link. A citation of the person as a whole is in no form."""

    rows = list(citations)
    await mark_rows_edited(db, workspace_id, Event, {row.event_id for row in rows}, actor_id)
    await mark_rows_edited(db, workspace_id, Family, {row.family_id for row in rows}, actor_id)
    names = {row.person_name_id for row in rows if row.person_name_id is not None}
    if names:
        people = await db.execute(
            select(PersonName.person_id).where(
                PersonName.workspace_id == workspace_id, PersonName.id.in_(names)
            )
        )
        await mark_rows_edited(db, workspace_id, Person, people.scalars(), actor_id)


__all__ = [
    "edit_values",
    "mark_cited_edited",
    "mark_edited",
    "mark_filled",
    "mark_rows_edited",
    "refuse_if_edited",
]
