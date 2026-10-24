"""The archive's kinship engine: the family graph with each person's sex and each
family's shown kind and ending, for the relation names and the People closeness order."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store
from app.domain.graph import FamilyGraph, shown_kind
from app.domain.kinship import KinshipEngine
from app.domain.people import ENDING_TYPES
from db.models import Event, EventParticipant, Person


async def kinship_engine(
    db: AsyncSession, workspace_id: UUID, rows: store.GraphRows, graph: FamilyGraph | None = None
) -> KinshipEngine:
    """The archive's kinship, over ``graph`` when given (the archive's graph with a change)."""

    rows_sex = await db.execute(
        select(Person.id, Person.sex).where(Person.workspace_id == workspace_id)
    )
    sex = {person_id: value for person_id, value in rows_sex}
    family_events = (
        await db.execute(
            select(EventParticipant.family_id, Event.type)
            .join(
                Event,
                (Event.id == EventParticipant.event_id)
                & (Event.workspace_id == EventParticipant.workspace_id),
            )
            .where(
                EventParticipant.workspace_id == workspace_id,
                EventParticipant.family_id.is_not(None),
                EventParticipant.role == "principal",
                Event.type.in_((*ENDING_TYPES, "marriage")),
            )
        )
    ).all()
    ended = {family_id for family_id, kind in family_events if kind in ENDING_TYPES}
    married = {family_id for family_id, kind in family_events if kind == "marriage"}
    kinds = {
        family_id: shown_kind(family.kind, family_id in married)
        for family_id, family in rows.families.items()
    }
    return KinshipEngine(graph or rows.graph, sex, kinds, ended)
