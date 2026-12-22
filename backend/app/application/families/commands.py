"""Families, their children and the tree's one-call "add a relative".

Every change runs under the archive lock and is checked against the whole
graph: nobody becomes their own ancestor, nobody has more than two birth
parents, a child is never a partner of its own family, and a pair of
partners has one family. A partner who is the other's ancestor is kept with
a warning in the answer (``warnings``).
"""

from __future__ import annotations

from dataclasses import replace
from uuid import UUID

from inator_backend_kit import uuid7
from inator_backend_kit.context import OperationContext
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.archive import edits, store, views
from app.application.archive.missing_links import forget_deleted
from app.application.families.warnings import family_warnings
from app.application.people.commands import insert_person
from app.contracts.families import (
    ChildAdd,
    ChildPatch,
    ChildRemovedOut,
    FamilyCreate,
    FamilyDeletedOut,
    FamilyOut,
    FamilyPatch,
    RelativeIn,
    RelativeKind,
    RelativeOut,
)
from app.contracts.people import PersonSummaryOut
from app.domain.graph import ChildLink, FamilyGraph, FamilyNode
from app.ports.persistence import UnitOfWorkFactory
from db.models import Family, FamilyChild, pair_key


def check_rules(graph: FamilyGraph, family_id: UUID, person_id: UUID, path: str) -> None:
    problem = graph.problem(family_id, person_id)
    if problem == "child_is_partner":
        raise errors.child_is_partner(path)
    if problem == "cycle":
        raise errors.cycle(path)
    if problem == "birth_parents":
        raise errors.too_many_birth_parents(path)


async def check_pair(
    db: AsyncSession,
    workspace_id: UUID,
    partner1_id: UUID | None,
    partner2_id: UUID | None,
    *,
    family_id: UUID | None,
    path: str,
) -> None:
    if partner1_id is not None and partner1_id == partner2_id:
        raise errors.same_partner(path)
    key = pair_key(partner1_id, partner2_id)
    if key is None:
        return
    statement = select(Family.id).where(Family.workspace_id == workspace_id, Family.pair_key == key)
    if family_id is not None:
        statement = statement.where(Family.id != family_id)
    existing = (await db.execute(statement)).scalar_one_or_none()
    if existing is not None:
        raise errors.duplicate_pair(existing, path)


def _with_child(node: FamilyNode, link: ChildLink) -> FamilyNode:
    links = [existing for existing in node.children if existing.child_id != link.child_id]
    position = min(link.position, len(links))
    links.insert(position, link)
    return replace(
        node,
        children=tuple(replace(item, position=index) for index, item in enumerate(links)),
    )


async def _write_children(
    db: AsyncSession, workspace_id: UUID, rows: store.GraphRows, node: FamilyNode
) -> None:
    """Make the family's child rows say what ``node`` says."""

    current = {link.child_id: link for link in rows.links.get(node.id, [])}
    wanted = {link.child_id for link in node.children}
    for child_id, row in current.items():
        if child_id not in wanted:
            await db.delete(row)
    for link in node.children:
        row = current.get(link.child_id)
        if row is None:
            row = FamilyChild(workspace_id=workspace_id, family_id=node.id, child_id=link.child_id)
            db.add(row)
        row.position, row.relation1, row.relation2 = link.position, link.relation1, link.relation2
    await db.flush()


async def _finish(
    db: AsyncSession,
    workspace: OperationContext,
    family_id: UUID,
    people: set[UUID | None],
    before: FamilyGraph,
) -> FamilyOut:
    workspace_id = workspace.workspace_id
    await store.touch_people(db, workspace_id, {pid for pid in people if pid is not None})
    await edits.mark_rows_edited(db, workspace_id, Family, {family_id}, workspace.actor_id)
    page = await views.family_page(db, workspace_id, family_id)
    return FamilyOut.model_validate(
        {**page, "warnings": await family_warnings(db, workspace, family_id, before)}
    )


def _members(node: FamilyNode) -> set[UUID | None]:
    return {*node.partners, *(link.child_id for link in node.children)}


async def create_family(
    payload: FamilyCreate,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> FamilyOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        await store.check_people(
            db,
            workspace_id,
            [
                (payload.partner1_id, "partner1_id"),
                (payload.partner2_id, "partner2_id"),
                *(
                    (child.person_id, f"children[{index}].person_id")
                    for index, child in enumerate(payload.children)
                ),
            ],
        )
        if payload.partner1_id is None and payload.partner2_id is None and not payload.children:
            raise errors.family_empty()
        await check_pair(
            db,
            workspace_id,
            payload.partner1_id,
            payload.partner2_id,
            family_id=None,
            path="partner2_id",
        )
        rows = await store.load_graph(db, workspace_id)
        node = FamilyNode(uuid7(), payload.partner1_id, payload.partner2_id, (), len(rows.families))
        graph = rows.graph.with_family(node)
        for partner_id, path in (
            (node.partner1_id, "partner1_id"),
            (node.partner2_id, "partner2_id"),
        ):
            if partner_id is not None:
                check_rules(graph, node.id, partner_id, path)
        for index, child in enumerate(payload.children):
            path = f"children[{index}].person_id"
            if node.link(child.person_id) is not None:
                raise errors.duplicate_child(path)
            node = _with_child(
                node,
                ChildLink(child.person_id, index, child.relation1.value, child.relation2.value),
            )
            graph = graph.with_family(node)
            check_rules(graph, node.id, child.person_id, path)
        family = Family(
            id=node.id, workspace_id=workspace_id, kind=payload.kind.value, note=payload.note
        )
        family.set_partners(node.partner1_id, node.partner2_id)
        db.add(family)
        await db.flush()
        await _write_children(db, workspace_id, rows, node)
        result = await _finish(db, workspace, node.id, _members(node), rows.graph)
        await uow.commit()
        return result


async def update_family(
    family_id: UUID,
    payload: FamilyPatch,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> FamilyOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        family = await store.get_family(db, workspace_id, family_id)
        await edits.refuse_if_edited(db, family, payload.seen_version, workspace.actor_id)
        patch = payload.model_dump(exclude_unset=True)
        partner1_id = patch.get("partner1_id", family.partner1_id)
        partner2_id = patch.get("partner2_id", family.partner2_id)
        await store.check_people(
            db, workspace_id, [(partner1_id, "partner1_id"), (partner2_id, "partner2_id")]
        )
        rows = await store.load_graph(db, workspace_id)
        before = rows.graph.families[family_id]
        if partner1_id is None and partner2_id is None and not before.children:
            raise errors.family_empty("partner1_id" if "partner1_id" in patch else "partner2_id")
        changed = "partner2_id" if partner2_id != family.partner2_id else "partner1_id"
        await check_pair(
            db, workspace_id, partner1_id, partner2_id, family_id=family_id, path=changed
        )
        node = replace(before, partner1_id=partner1_id, partner2_id=partner2_id)
        if payload.children_relation is not None:
            # The children's relation to the partner this patch links, in the same command:
            # a refused partner leaves no relation changed.
            field = "relation1" if "partner1_id" in patch and partner1_id else "relation2"
            node = replace(
                node,
                children=tuple(
                    replace(link, **{field: payload.children_relation.value})
                    for link in node.children
                ),
            )
        graph = rows.graph.with_family(node)
        if payload.children_relation is not None:
            for link in node.children:
                check_rules(graph, family_id, link.child_id, "children_relation")
        for partner_id, path in ((partner1_id, "partner1_id"), (partner2_id, "partner2_id")):
            if partner_id is not None:
                check_rules(graph, family_id, partner_id, path)
        if payload.children_relation is not None:
            await _write_children(db, workspace_id, rows, node)
        family.set_partners(partner1_id, partner2_id)
        if payload.kind is not None:
            family.kind = payload.kind.value
        if "note" in patch:
            family.note = patch["note"]
        await db.flush()
        result = await _finish(
            db, workspace, family_id, _members(before) | _members(node), rows.graph
        )
        await uow.commit()
        return result


async def delete_family(
    family_id: UUID,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> FamilyDeletedOut:
    """The union goes with its child links and its events (the people stay)."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        family = await store.get_family(db, workspace_id, family_id)
        rows = await store.load_graph(db, workspace_id)
        members = _members(rows.graph.families[family_id])
        db.expunge(family)
        await store.delete_families(db, workspace_id, {family_id})
        await forget_deleted(db, workspace_id)
        await store.touch_people(db, workspace_id, {pid for pid in members if pid is not None})
        await uow.commit()
        return FamilyDeletedOut(ok=True)


async def add_child(
    family_id: UUID,
    payload: ChildAdd,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> FamilyOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        await store.get_family(db, workspace_id, family_id)
        await store.check_people(db, workspace_id, [(payload.person_id, "person_id")])
        rows = await store.load_graph(db, workspace_id)
        node = rows.graph.families[family_id]
        if node.link(payload.person_id) is not None:
            raise errors.duplicate_child("person_id")
        position = len(node.children) if payload.position is None else payload.position
        node = _with_child(
            node,
            ChildLink(
                payload.person_id, position, payload.relation1.value, payload.relation2.value
            ),
        )
        check_rules(rows.graph.with_family(node), family_id, payload.person_id, "person_id")
        await _write_children(db, workspace_id, rows, node)
        result = await _finish(db, workspace, family_id, _members(node), rows.graph)
        await uow.commit()
        return result


async def update_child(
    family_id: UUID,
    person_id: UUID,
    payload: ChildPatch,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> FamilyOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        family = await store.get_family(db, workspace_id, family_id)
        await edits.refuse_if_edited(db, family, payload.seen_version, workspace.actor_id)
        rows = await store.load_graph(db, workspace_id)
        node = rows.graph.families[family_id]
        link = node.link(person_id)
        if link is None:
            raise errors.child_not_found()
        updated = replace(
            link,
            relation1=payload.relation1.value if payload.relation1 else link.relation1,
            relation2=payload.relation2.value if payload.relation2 else link.relation2,
            position=link.position if payload.position is None else payload.position,
        )
        node = _with_child(node, updated)
        path = "relation1" if payload.relation1 else "relation2"
        check_rules(rows.graph.with_family(node), family_id, person_id, path)
        await _write_children(db, workspace_id, rows, node)
        result = await _finish(db, workspace, family_id, _members(node), rows.graph)
        await uow.commit()
        return result


async def remove_child(
    family_id: UUID,
    person_id: UUID,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> ChildRemovedOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        await store.get_family(db, workspace_id, family_id)
        rows = await store.load_graph(db, workspace_id)
        before = rows.graph.families[family_id]
        if before.link(person_id) is None:
            raise errors.child_not_found()
        node = replace(
            before,
            children=tuple(
                replace(link, position=index)
                for index, link in enumerate(
                    link for link in before.children if link.child_id != person_id
                )
            ),
        )
        await _write_children(db, workspace_id, rows, node)
        deleted = family_id in await store.delete_empty_families(db, workspace_id, {family_id})
        if deleted:
            await forget_deleted(db, workspace_id)
        await store.touch_people(db, workspace_id, {pid for pid in _members(before) if pid})
        if not deleted:
            await edits.mark_rows_edited(db, workspace_id, Family, {family_id}, workspace.actor_id)
        await uow.commit()
        return ChildRemovedOut(ok=True, family_deleted=deleted)


async def add_relative(
    person_id: UUID,
    payload: RelativeIn,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> RelativeOut:
    """One call, one transaction: the new or linked person and the family
    the link went into."""

    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.lock_archive(db, workspace_id)
        await store.get_person(db, workspace_id, person_id)
        if payload.person_id is not None:
            await store.check_people(db, workspace_id, [(payload.person_id, "person_id")])
            relative_id = payload.person_id
        else:
            assert payload.person is not None
            relative_id = (await insert_person(db, workspace_id, payload.person)).id
        if payload.family_id is not None:
            await store.check_families(db, workspace_id, [(payload.family_id, "family_id")])
        if payload.other_parent_id is not None:
            await store.check_people(
                db, workspace_id, [(payload.other_parent_id, "other_parent_id")]
            )
        rows = await store.load_graph(db, workspace_id)
        graph = rows.graph
        relation = payload.child_relation.value
        path = "person_id" if payload.person_id is not None else "person"
        existing: FamilyNode | None
        node: FamilyNode

        if payload.relation is RelativeKind.PARENT:
            existing = graph.family_for_parent(person_id, relation)
            if existing is None:
                # Both slots carry the relation: an adoptive family never
                # passes for the birth family a later birth parent goes into.
                node = FamilyNode(
                    uuid7(),
                    relative_id,
                    None,
                    (ChildLink(person_id, 0, relation, relation),),
                    len(rows.families),
                )
            else:
                if existing.partner1_id is not None and existing.partner2_id is not None:
                    raise errors.family_full(existing.id)
                link = existing.link(person_id)
                assert link is not None
                if existing.partner1_id is None:
                    node = replace(existing, partner1_id=relative_id)
                    link = replace(link, relation1=relation)
                else:
                    node = replace(existing, partner2_id=relative_id)
                    link = replace(link, relation2=relation)
                node = _with_child(node, link)
            await check_pair(
                db,
                workspace_id,
                node.partner1_id,
                node.partner2_id,
                family_id=existing.id if existing else None,
                path=path,
            )
            changed = [relative_id, person_id]
        elif payload.relation is RelativeKind.PARTNER:
            existing = None
            await check_pair(db, workspace_id, person_id, relative_id, family_id=None, path=path)
            node = FamilyNode(uuid7(), person_id, relative_id, (), len(rows.families))
            changed = [person_id, relative_id]
        elif payload.relation is RelativeKind.CHILD:
            other_id = payload.other_parent_id
            if payload.family_id is not None:
                existing = graph.families[payload.family_id]
                if existing.slot_of(person_id) is None:
                    raise errors.not_a_partner("family_id")
            elif other_id is not None:
                # A new couple: refused like a new partner when the two already have one.
                await check_pair(
                    db, workspace_id, person_id, other_id, family_id=None, path="other_parent_id"
                )
                existing = None
            elif payload.without_partner:
                # A family of their own, beside any partner-less one (an adopted child's).
                existing = None
            else:
                own = graph.partner_families(person_id)
                if len(own) > 1:
                    raise errors.family_required([family.id for family in own])
                existing = own[0] if own else None
            if existing is None:
                node = FamilyNode(uuid7(), person_id, other_id, (), len(rows.families))
            else:
                node = existing
            if node.link(relative_id) is not None:
                raise errors.duplicate_child(path)
            node = _with_child(node, ChildLink(relative_id, len(node.children), relation, relation))
            changed = [relative_id]
            if other_id is not None:
                check_rules(graph.with_family(node), node.id, other_id, "other_parent_id")
        else:
            existing = graph.birth_family(person_id)
            node = existing or FamilyNode(
                uuid7(), None, None, (ChildLink(person_id, 0),), len(rows.families)
            )
            if node.link(relative_id) is not None:
                raise errors.duplicate_child(path)
            node = _with_child(node, ChildLink(relative_id, len(node.children), relation, relation))
            changed = [relative_id]

        updated = graph.with_family(node)
        for changed_id in changed:
            check_rules(updated, node.id, changed_id, path)
        if existing is None:
            family = Family(id=node.id, workspace_id=workspace_id)
            db.add(family)
        else:
            family = rows.families[node.id]
        family.set_partners(node.partner1_id, node.partner2_id)
        await db.flush()
        await _write_children(db, workspace_id, rows, node)
        family_out = await _finish(
            db, workspace, node.id, _members(node) | {person_id, relative_id}, rows.graph
        )
        summary = (await views.summaries(db, workspace_id, [relative_id]))[relative_id]
        result = RelativeOut(person=PersonSummaryOut.model_validate(summary), family=family_out)
        await uow.commit()
        return result
