"""Events and who took part in them.

Several events of one type per person are competing claims (birth 1921 per
the metric book, 1923 per the military card); per principal and type one is
preferred, and lifespans and the tree use it.
"""

from __future__ import annotations

from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.archive import edits, store, views
from app.application.archive.missing_links import forget_deleted
from app.application.places import writes as place_writes
from app.application.sources import writes as source_writes
from app.contracts.events import (
    EventCreate,
    EventDeletedOut,
    EventOut,
    EventPatch,
    EventType,
    ParticipantIn,
    PreferredIn,
)
from app.domain.people import FAMILY_EVENT_TYPES, INDIVIDUAL_EVENT_TYPES
from app.ports.persistence import UnitOfWorkFactory
from db.models import Event, EventParticipant, Family


async def _check_participants(
    db: AsyncSession, workspace_id: UUID, event_type: str, participants: list[ParticipantIn]
) -> None:
    await store.check_people(
        db,
        workspace_id,
        [
            (item.person_id, f"participants[{index}].person_id")
            for index, item in enumerate(participants)
        ],
    )
    await store.check_families(
        db,
        workspace_id,
        [
            (item.family_id, f"participants[{index}].family_id")
            for index, item in enumerate(participants)
        ],
    )
    seen: set[UUID] = set()
    principals: list[tuple[int, ParticipantIn]] = []
    for index, item in enumerate(participants):
        target = item.person_id or item.family_id
        assert target is not None
        if target in seen:
            raise errors.duplicate_participant(f"participants[{index}]")
        seen.add(target)
        if item.role.value == "principal":
            principals.append((index, item))
        elif item.family_id is not None:
            raise errors.principal_kind(
                f"participants[{index}].family_id", "Only a principal can be a family"
            )
    if not principals:
        raise errors.principal_required()
    family_principals = [(index, item) for index, item in principals if item.family_id]
    person_principals = [(index, item) for index, item in principals if item.person_id]
    individual = event_type in INDIVIDUAL_EVENT_TYPES
    family = event_type in FAMILY_EVENT_TYPES
    if family and not individual and person_principals:
        raise errors.principal_kind(
            f"participants[{person_principals[0][0]}].person_id",
            "A family event's principal is the family",
        )
    if individual and not family and family_principals:
        raise errors.principal_kind(
            f"participants[{family_principals[0][0]}].family_id",
            "An individual event's principals are people",
        )
    if family_principals and person_principals:
        raise errors.principal_kind(
            f"participants[{family_principals[0][0]}].family_id",
            "The principals are people or one family, not both",
        )
    if len(family_principals) > 1:
        raise errors.principal_kind(
            f"participants[{family_principals[1][0]}].family_id",
            "A family event has one family principal",
        )


async def _replace_participants(
    db: AsyncSession, workspace_id: UUID, event: Event, participants: list[ParticipantIn]
) -> set[UUID]:
    """Write the list; the targets that left or joined are returned."""

    before = (await store.event_participants(db, workspace_id, {event.id})).get(event.id, [])
    kept = {(row.person_id, row.family_id, row.role): row.preferred for row in before}
    await db.execute(
        delete(EventParticipant).where(
            EventParticipant.workspace_id == workspace_id, EventParticipant.event_id == event.id
        ),
        execution_options={"synchronize_session": False},
    )
    for row in before:
        db.expunge(row)
    for position, item in enumerate(participants):
        db.add(
            EventParticipant(
                workspace_id=workspace_id,
                event_id=event.id,
                person_id=item.person_id,
                family_id=item.family_id,
                role=item.role.value,
                position=position,
                preferred=kept.get((item.person_id, item.family_id, item.role.value), False),
            )
        )
    await db.flush()
    return {row.person_id or row.family_id for row in before} | {  # type: ignore[misc]
        item.person_id or item.family_id for item in participants
    }


async def _settle_and_touch(
    db: AsyncSession, workspace_id: UUID, targets: set[UUID], keep=None
) -> None:
    families = await _family_targets(db, workspace_id, targets)
    people = targets - families
    await store.settle_preferred(
        db, workspace_id, person_ids=people, family_ids=families, keep=keep
    )
    partners = await store.family_partner_ids(db, workspace_id, families)
    await store.touch_people(db, workspace_id, people | partners)
    await store.touch_families(db, workspace_id, families)


async def _family_targets(db: AsyncSession, workspace_id: UUID, targets: set[UUID]) -> set[UUID]:
    if not targets:
        return set()
    return set(
        (
            await db.execute(
                select(Family.id).where(Family.workspace_id == workspace_id, Family.id.in_(targets))
            )
        ).scalars()
    )


async def create_event(
    payload: EventCreate,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> EventOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        await _check_participants(db, workspace_id, payload.type.value, payload.participants)
        await place_writes.check_place(db, workspace_id, payload.place_id)
        event = Event(
            workspace_id=workspace_id,
            type=payload.type.value,
            custom_type=payload.custom_type,
            place_id=payload.place_id,
            place_text=payload.place_text,
            description=payload.description,
            note=payload.note,
        )
        store.write_date(event, payload.date.value() if payload.date else None)
        db.add(event)
        await db.flush()
        targets = await _replace_participants(db, workspace_id, event, payload.participants)
        await source_writes.replace_citations(
            db, workspace_id, payload.citations, target={"event_id": event.id}, path="citations"
        )
        await _settle_and_touch(db, workspace_id, targets)
        result = EventOut.model_validate(await views.event_page(db, workspace_id, event.id))
        await uow.commit()
        return result


async def update_event(
    event_id: UUID,
    payload: EventPatch,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> EventOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        event = await store.get_event(db, workspace_id, event_id)
        await edits.refuse_if_edited(db, event, payload.seen_version, workspace.actor_id)
        patch = payload.model_dump(exclude_unset=True)
        event_type = payload.type.value if payload.type else event.type
        custom_type = patch.get("custom_type", event.custom_type)
        if event_type == EventType.CUSTOM.value and custom_type is None:
            raise errors.custom_type(required=True)
        if event_type != EventType.CUSTOM.value:
            if "custom_type" in patch and custom_type is not None:
                raise errors.custom_type(required=False)
            custom_type = None
        participants = payload.participants
        if participants is None:
            current = (await store.event_participants(db, workspace_id, {event_id})).get(
                event_id, []
            )
            participants = [
                ParticipantIn(person_id=row.person_id, family_id=row.family_id, role=row.role)
                for row in current
            ]
            replace_list = False
        else:
            replace_list = True
        await _check_participants(db, workspace_id, event_type, participants)
        if "place_id" in patch:
            await place_writes.check_place(db, workspace_id, payload.place_id)
        event.type, event.custom_type = event_type, custom_type
        for field in ("place_id", "place_text", "description", "note"):
            if field in patch:
                setattr(event, field, patch[field])
        if "date" in patch:
            store.write_date(event, payload.date.value() if payload.date else None)
        edits.mark_edited(event, workspace.actor_id)
        await db.flush()
        if replace_list:
            targets = await _replace_participants(db, workspace_id, event, participants)
        else:
            targets = {item.person_id or item.family_id for item in participants}  # type: ignore[misc]
        if payload.citations is not None:
            await source_writes.replace_citations(
                db, workspace_id, payload.citations, target={"event_id": event_id}, path="citations"
            )
        await _settle_and_touch(db, workspace_id, targets)
        result = EventOut.model_validate(await views.event_page(db, workspace_id, event_id))
        await uow.commit()
        return result


async def delete_event(
    event_id: UUID,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> EventDeletedOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        event = await store.get_event(db, workspace_id, event_id)
        current = (await store.event_participants(db, workspace_id, {event_id})).get(event_id, [])
        targets = {row.person_id or row.family_id for row in current}
        await db.execute(
            delete(Event).where(Event.workspace_id == workspace_id, Event.id == event.id),
            execution_options={"synchronize_session": False},
        )
        db.expunge(event)
        for row in current:
            db.expunge(row)
        await forget_deleted(db, workspace_id)
        await _settle_and_touch(db, workspace_id, targets)  # type: ignore[arg-type]
        await uow.commit()
        return EventDeletedOut(ok=True)


async def set_preferred(
    event_id: UUID,
    payload: PreferredIn,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> EventOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        await store.get_event(db, workspace_id, event_id)
        target = payload.person_id or payload.family_id
        assert target is not None
        current = (await store.event_participants(db, workspace_id, {event_id})).get(event_id, [])
        if not any(
            (row.person_id or row.family_id) == target and row.role == "principal"
            for row in current
        ):
            raise errors.not_a_principal("person_id" if payload.person_id else "family_id")
        await _settle_and_touch(db, workspace_id, {target}, keep={(target, event_id)})
        result = EventOut.model_validate(await views.event_page(db, workspace_id, event_id))
        await uow.commit()
        return result
