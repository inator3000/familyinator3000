"""Close family: each member's own people in an archive.

A member's list is theirs alone (``user_id`` is always the caller's), never archive data:
the GEDCOM export does not read it, an import undo takes its people's rows with it (the
person's foreign key cascades) and never counts them as a change, and a merge moves them
to the person who stays (``people/merge.py``)."""

from __future__ import annotations

from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store
from app.application.archive.kinship import kinship_engine
from app.application.archive.summaries import snapshot
from app.application.tree.queries import NAMERS, tree_settings
from app.contracts.people import CloseFamilyIn, CloseFamilyOut, CloseSuggestionsOut
from app.domain.graph import FamilyGraph
from app.ports.persistence import UnitOfWorkFactory
from db.models import ClosePerson


def _name_order(summary: dict) -> tuple[str, str, str]:
    return (
        (summary["surname"] or "").casefold(),
        (summary["given"] or "").casefold(),
        summary["display_name"].casefold(),
    )


async def list_close(workspace: OperationContext, db: AsyncSession) -> CloseFamilyOut:
    ids = await store.close_person_ids(db, workspace.workspace_id, workspace.actor_id)
    if not ids:
        return CloseFamilyOut(items=[], total=0)
    snap = await snapshot(db, workspace.workspace_id, ids)
    summaries = sorted((snap.summary(pid) for pid in ids), key=_name_order)
    return CloseFamilyOut.model_validate({"items": summaries, "total": len(summaries)})


async def add_close(
    payload: CloseFamilyIn,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> CloseFamilyOut:
    workspace_id, user_id = workspace.workspace_id, workspace.actor_id
    async with uow_factory() as uow:
        wanted = list(dict.fromkeys(payload.person_ids))
        await store.check_people(
            db, workspace_id, [(pid, f"person_ids.{i}") for i, pid in enumerate(wanted)]
        )
        have = await store.close_person_ids(db, workspace_id, user_id)
        for person_id in wanted:
            if person_id not in have:
                db.add(ClosePerson(workspace_id=workspace_id, user_id=user_id, person_id=person_id))
        await db.flush()
        result = await list_close(workspace, db)
        await uow.commit()
        return result


async def remove_close(
    person_id: UUID,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> CloseFamilyOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.check_people(db, workspace_id, [(person_id, "person_id")])
        await db.execute(
            delete(ClosePerson).where(
                ClosePerson.workspace_id == workspace_id,
                ClosePerson.user_id == workspace.actor_id,
                ClosePerson.person_id == person_id,
            ),
            execution_options={"synchronize_session": False},
        )
        result = await list_close(workspace, db)
        await uow.commit()
        return result


def suggested_relatives(graph: FamilyGraph, home: UUID) -> list[UUID]:
    """The Home person's parents, partners, children, siblings (half-siblings too),
    grandparents and grandchildren, in that order, each once; never the Home person."""

    parents = sorted(graph.parent_ids(home))
    partners = graph.partner_ids(home)
    children = graph.children_ids(home)
    siblings: dict[UUID, None] = {}
    for family in graph.child_families(home):
        for link in sorted(family.children, key=lambda link: link.position):
            siblings.setdefault(link.child_id, None)
    for parent in parents:
        for child in graph.children_ids(parent):
            siblings.setdefault(child, None)
    grandparents = [gp for parent in parents for gp in sorted(graph.parent_ids(parent))]
    grandchildren = [gc for child in children for gc in graph.children_ids(child)]
    found: dict[UUID, None] = {}
    for group in (parents, partners, children, list(siblings), grandparents, grandchildren):
        for person_id in group:
            if person_id != home:
                found.setdefault(person_id, None)
    return list(found)


async def suggest_close(workspace: OperationContext, db: AsyncSession) -> CloseSuggestionsOut:
    workspace_id = workspace.workspace_id
    home = await store.home_person_id(db, workspace_id, workspace.actor_id)
    if home is None:
        return CloseSuggestionsOut(home=None, items=[])
    snap = await snapshot(db, workspace_id)
    have = await store.close_person_ids(db, workspace_id, workspace.actor_id)
    wanted = [pid for pid in suggested_relatives(snap.graph, home) if pid not in have]
    engine = await kinship_engine(db, workspace_id, snap.rows)
    # In the member's relation language, as the tree and the path name them.
    language = (await tree_settings(db, workspace)).relation_language
    relations = engine.relations(home, wanted, NAMERS[language])
    return CloseSuggestionsOut.model_validate(
        {
            "home": snap.summary(home),
            "items": [
                {
                    "person": snap.summary(pid),
                    "relation": relation.name if (relation := relations.get(pid)) else "relative",
                }
                for pid in wanted
            ],
        }
    )
