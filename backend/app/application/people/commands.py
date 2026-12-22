from __future__ import annotations

from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import edits, store, views
from app.application.archive.missing_links import forget_deleted
from app.application.errors import name_not_found, person_merge_relation_choice
from app.application.families.warnings import merge_warnings
from app.application.imports.preview import refuse_while_importing
from app.application.media import reads as media_reads
from app.application.media.cleanup import remove_stored
from app.application.people import merge
from app.application.places import writes as place_writes
from app.application.sources import writes as source_writes
from app.contracts.people import (
    NotDuplicateIn,
    NotNeededIn,
    PersonCreate,
    PersonDeletedOut,
    PersonMergeIn,
    PersonMergeOut,
    PersonOut,
    PersonPatch,
    VitalIn,
)
from app.domain import duplicates
from app.ports.files import FileStore
from app.ports.persistence import UnitOfWorkFactory
from db.models import (
    DuplicateDismissal,
    Event,
    EventParticipant,
    Family,
    FamilyChild,
    Person,
    PersonName,
    SuggestionDismissal,
)


async def insert_event(
    db: AsyncSession,
    workspace_id: UUID,
    *,
    event_type: str,
    vital: VitalIn,
    person_id: UUID,
    preferred: bool,
) -> Event:
    event = Event(
        workspace_id=workspace_id,
        type=event_type,
        place_id=vital.place_id,
        place_text=vital.place_text,
    )
    store.write_date(event, vital.date.value() if vital.date else None)
    db.add(event)
    await db.flush()
    db.add(
        EventParticipant(
            workspace_id=workspace_id,
            event_id=event.id,
            person_id=person_id,
            role="principal",
            position=0,
            preferred=preferred,
        )
    )
    return event


async def insert_person(db: AsyncSession, workspace_id: UUID, payload: PersonCreate) -> Person:
    """A new person with their names and the birth / death they came with."""

    person = Person(
        workspace_id=workspace_id,
        sex=payload.sex.value,
        living_override=payload.living_override,
        biography=payload.biography,
    )
    db.add(person)
    await db.flush()
    for position, name_in in enumerate(payload.names):
        name = PersonName(workspace_id=workspace_id, person_id=person.id, position=position)
        store.set_name_fields(name, name_in.model_dump())
        db.add(name)
    for event_type, vital in (("birth", payload.birth), ("death", payload.death)):
        if vital is not None:
            await place_writes.check_place(
                db, workspace_id, vital.place_id, f"{event_type}.place_id"
            )
            await insert_event(
                db,
                workspace_id,
                event_type=event_type,
                vital=vital,
                person_id=person.id,
                preferred=True,
            )
    await db.flush()
    return person


async def create_person(
    payload: PersonCreate,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> PersonOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        person = await insert_person(db, workspace_id, payload)
        result = PersonOut.model_validate(await views.person_page(db, workspace_id, person.id))
        await uow.commit()
        return result


async def update_person(
    person_id: UUID,
    payload: PersonPatch,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> PersonOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        person = await store.get_person(db, workspace_id, person_id)
        await edits.refuse_if_edited(db, person, payload.seen_version, workspace.actor_id)
        patch = payload.model_dump(exclude_unset=True)
        if payload.sex is not None:
            person.sex = payload.sex.value
        for field in ("living_override", "biography"):
            if field in patch:
                setattr(person, field, patch[field])
        if payload.names is not None:
            current = {
                name.id: name
                for name in (await store.load_names(db, workspace_id, {person_id})).get(
                    person_id, []
                )
            }
            kept: set[UUID] = set()
            for index, name_in in enumerate(payload.names):
                if name_in.id is not None and (name_in.id not in current or name_in.id in kept):
                    raise name_not_found(f"names[{index}].id")
                if name_in.id is not None:
                    kept.add(name_in.id)
            await db.execute(
                delete(PersonName).where(
                    PersonName.workspace_id == workspace_id,
                    PersonName.person_id == person_id,
                    PersonName.id.not_in(kept) if kept else PersonName.id.is_not(None),
                ),
                execution_options={"synchronize_session": False},
            )
            new_names: dict[int, PersonName] = {}
            for position, name_in in enumerate(payload.names):
                fields = name_in.model_dump(exclude={"id", "citations"})
                if name_in.id is not None:
                    name = current[name_in.id]
                else:
                    name = PersonName(workspace_id=workspace_id, person_id=person_id)
                    db.add(name)
                    new_names[position] = name
                name.position = position
                store.set_name_fields(name, fields)
            await db.flush()
            for index, name_in in enumerate(payload.names):
                if name_in.citations is None:
                    continue
                name = current[name_in.id] if name_in.id is not None else new_names[index]
                await source_writes.replace_citations(
                    db,
                    workspace_id,
                    name_in.citations,
                    target={"person_name_id": name.id},
                    path=f"names[{index}].citations",
                )
        # Any edit, even one that leaves the row as it was, is an edit.
        edits.mark_edited(person, workspace.actor_id)
        await db.flush()
        result = PersonOut.model_validate(await views.person_page(db, workspace_id, person_id))
        await uow.commit()
        return result


async def delete_person(
    person_id: UUID,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    file_store: FileStore,
) -> PersonDeletedOut:
    """The person goes with their part in every event (events left without a
    principal go too), their child links and their partner slots; families
    left with nobody go too."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        person = await store.get_person(db, workspace_id, person_id)
        rows = await store.load_graph(db, workspace_id)
        graph = rows.graph
        families = {family.id for family in graph.partner_families(person_id)} | {
            family.id for family in graph.child_families(person_id)
        }
        relatives = (
            set(graph.partner_ids(person_id))
            | set(graph.children_ids(person_id))
            | graph.parent_ids(person_id)
        )
        portraits = await media_reads.portrait_ids(db, workspace_id, person_ids=[person_id])
        attended = await store.remove_participations(db, workspace_id, person_id=person_id)
        await edits.mark_rows_edited(db, workspace_id, Event, attended, workspace.actor_id)
        await db.execute(
            delete(FamilyChild).where(
                FamilyChild.workspace_id == workspace_id, FamilyChild.child_id == person_id
            ),
            execution_options={"synchronize_session": False},
        )
        for family in (
            await db.execute(
                select(Family)
                .where(
                    Family.workspace_id == workspace_id,
                    or_(Family.partner1_id == person_id, Family.partner2_id == person_id),
                )
                .execution_options(populate_existing=True)
            )
        ).scalars():
            family.set_partners(
                None if family.partner1_id == person_id else family.partner1_id,
                None if family.partner2_id == person_id else family.partner2_id,
            )
        await db.flush()
        await store.delete_empty_families(db, workspace_id, families)
        await db.execute(
            delete(Person).where(Person.workspace_id == workspace_id, Person.id == person.id),
            execution_options={"synchronize_session": False},
        )
        db.expunge(person)
        await forget_deleted(db, workspace_id)
        await store.touch_people(db, workspace_id, relatives - {person_id})
        await edits.mark_rows_edited(db, workspace_id, Family, families, workspace.actor_id)
        await uow.commit()
    await remove_stored(file_store, workspace_id, portraits)
    return PersonDeletedOut(ok=True)


async def merge_person(
    person_id: UUID,
    payload: PersonMergeIn,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
    file_store: FileStore,
    *,
    preview: bool = False,
) -> PersonMergeOut:
    """Merge the person into ``payload.into`` (``app.application.people.merge``). The
    preview runs the same merge and rolls it back: what it shows is what happens."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        # A running import (or undo) may still cancel what it wrote: a merge waits.
        await refuse_while_importing(db, workspace_id)
        await store.get_person(db, workspace_id, person_id)
        await store.check_people(db, workspace_id, [(payload.into, "into")])
        before = (await store.load_graph(db, workspace_id)).graph
        choices = {
            (choice.family_id, choice.child_id, choice.parent_id): choice.relation.value
            for choice in payload.relations
        }
        counts = await merge.merge_people(
            db, workspace_id, person_id, payload.into, choices, actor_id=workspace.actor_id
        )
        conflicts = counts.relation_conflicts
        for index, choice in enumerate(payload.relations):
            if not any(
                (row.family, row.child, row.parent)
                == (choice.family_id, choice.child_id, choice.parent_id)
                and choice.relation.value in (row.kept, row.other)
                for row in conflicts
            ):
                raise person_merge_relation_choice(index)
        warnings = await merge_warnings(db, workspace, before, person_id, payload.into)
        names = await views.summaries(
            db,
            workspace_id,
            (
                {person for row in conflicts for person in (row.child, row.parent, row.co_parent)}
                | {row.about for row in counts.dropped if isinstance(row.about, UUID)}
            )
            - {None},
        )
        result = PersonMergeOut.model_validate(
            {
                "person": await views.person_page(db, workspace_id, payload.into),
                "moves": {
                    "names": counts.names,
                    "names_same": counts.names_same,
                    "events": counts.events,
                    "events_same": counts.events_same,
                    "families": counts.families,
                    "families_joined": counts.families_joined,
                    "parents": counts.parents,
                    "citations": counts.citations,
                    "media": counts.media,
                    "portrait": counts.portrait,
                    "biography": counts.biography,
                    "home": counts.home,
                    "missing_media": counts.missing_media,
                },
                "warnings": warnings,
                "dropped": [
                    {
                        "field": row.field,
                        "kept": row.kept,
                        "other": row.other,
                        "about": names[row.about]["display_name"]
                        if isinstance(row.about, UUID)
                        else row.about,
                    }
                    for row in counts.dropped
                ],
                "relation_conflicts": [
                    {
                        "family_id": row.family,
                        "child_id": row.child,
                        "child_name": names[row.child]["display_name"],
                        "parent_id": row.parent,
                        "parent_name": names[row.parent]["display_name"],
                        "co_parent_name": names[row.co_parent]["display_name"]
                        if row.co_parent
                        else None,
                        "kept": row.kept,
                        "other": row.other,
                        "chosen": choices.get((row.family, row.child, row.parent), row.kept),
                    }
                    for row in conflicts
                ],
            }
        )
        if preview:
            return result
        await uow.commit()
    await remove_stored(file_store, workspace_id, counts.dropped_portraits)
    return result


async def not_duplicate(
    person_id: UUID,
    payload: NotDuplicateIn,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> PersonOut:
    """The two are different people: the pair is never suggested again (once is enough)."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        await store.get_person(db, workspace_id, person_id)
        await store.check_people(db, workspace_id, [(payload.other, "other")])
        if payload.other != person_id:
            first, second = duplicates.pair(person_id, payload.other)
            if await db.get(DuplicateDismissal, (workspace_id, first, second)) is None:
                db.add(
                    DuplicateDismissal(
                        workspace_id=workspace_id, person1_id=first, person2_id=second
                    )
                )
                await db.flush()
        result = PersonOut.model_validate(await views.person_page(db, workspace_id, person_id))
        await uow.commit()
        return result


async def not_needed(
    person_id: UUID,
    payload: NotNeededIn,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> PersonOut:
    """The suggestion does not apply to the person: never suggested for them again (once is
    enough)."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        await store.get_person(db, workspace_id, person_id)
        key = (workspace_id, person_id, payload.kind.value)
        if await db.get(SuggestionDismissal, key) is None:
            db.add(
                SuggestionDismissal(
                    workspace_id=workspace_id, person_id=person_id, kind=payload.kind.value
                )
            )
            await db.flush()
        result = PersonOut.model_validate(await views.person_page(db, workspace_id, person_id))
        await uow.commit()
        return result
