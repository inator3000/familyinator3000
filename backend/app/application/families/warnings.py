"""What is odd about a family but saved all the same (Misaka 19173, B-P3-2).

A person may be made the partner of their own ancestor (old records and imports
hold such things): the family is kept, and the answers say what the two are to
each other, in the member's relation language, so whoever made it sees the slip
("як в тому мемі"). Becoming one's own ancestor stays refused (``family.cycle``).

A family's own answer always carries its warning. A write that gives children new
parents (a parent, a child or a partner linked) can make a slip in another family:
a descendant's partner who has just become their ancestor. Those new ones come on
the same answer, so the sheet that made the link can say so. A merge of two
people can too (a duplicate of an ancestor merged into a partner): its preview and
its answer carry the new ones (``merge_warnings``).
"""

from __future__ import annotations

from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store, views
from app.application.archive.kinship import kinship_engine
from app.application.tree.queries import NAMERS, tree_settings
from app.contracts.tree import RelationLanguage
from app.domain.graph import FamilyGraph

PARTNER_IS_RELATIVE = "family.partner_is_relative"


def _slips(graph: FamilyGraph, family_ids: set[UUID]) -> dict[UUID, tuple[UUID, UUID]]:
    """family id -> (ancestor, descendant) for each family whose partners are both."""

    found = {}
    for family_id in family_ids:
        node = graph.families.get(family_id)
        if node is None or node.partner1_id is None or node.partner2_id is None:
            continue
        one, other = node.partner1_id, node.partner2_id
        if other in graph.ancestors(one):
            found[family_id] = (other, one)
        elif one in graph.ancestors(other):
            found[family_id] = (one, other)
    return found


async def family_warnings(
    db: AsyncSession,
    workspace: OperationContext,
    family_id: UUID,
    before: FamilyGraph | None = None,
) -> list[dict]:
    """The family's own warning, and with ``before`` (the graph before the write)
    every slip the write made in a family of the children's line below it."""

    workspace_id = workspace.workspace_id
    rows = await store.load_graph(db, workspace_id)
    graph = rows.graph
    candidates = {family_id}
    node = graph.families.get(family_id)
    if before is not None and node is not None:
        below: set[UUID] = set()
        for link in node.children:
            below |= {link.child_id, *graph.descendants(link.child_id)}
        for person_id in below:
            candidates |= {family.id for family in graph.partner_families(person_id)}
    slips = _slips(graph, candidates)
    if before is not None:
        old = _slips(before, set(slips) - {family_id})
        slips = {key: pair for key, pair in slips.items() if key == family_id or key not in old}
    return await _described(db, workspace, rows, slips, first=family_id)


async def merge_warnings(
    db: AsyncSession, workspace: OperationContext, before: FamilyGraph, source: UUID, target: UUID
) -> list[dict]:
    """The slips a merge of ``source`` into ``target`` makes (the graph after it is in
    ``db``): pairs that were not an ancestor and a descendant before, with ``source``
    read as ``target``."""

    rows = await store.load_graph(db, workspace.workspace_id)

    def same(person_id: UUID) -> UUID:
        return target if person_id == source else person_id

    old = {
        (same(ancestor), same(descendant))
        for ancestor, descendant in _slips(before, set(before.families)).values()
    }
    slips = {
        family_id: pair
        for family_id, pair in _slips(rows.graph, set(rows.graph.families)).items()
        if pair not in old
    }
    return await _described(db, workspace, rows, slips)


async def _described(
    db: AsyncSession,
    workspace: OperationContext,
    rows: store.GraphRows,
    slips: dict[UUID, tuple[UUID, UUID]],
    first: UUID | None = None,
) -> list[dict]:
    """Each slip as the answer's warning, worded in the member's relation language."""

    if not slips:
        return []
    workspace_id = workspace.workspace_id
    graph = rows.graph
    language = (await tree_settings(db, workspace)).relation_language
    namer = NAMERS[language]
    people = {person for pair in slips.values() for person in pair}
    names = await views.summaries(db, workspace_id, people)
    found = []
    for slip_family, (ancestor, descendant) in sorted(
        slips.items(), key=lambda item: item[0] != first
    ):
        # Named without this partnership, or the nearest name would be "wife".
        without = FamilyGraph(f for f in graph.families.values() if f.id != slip_family)
        engine = await kinship_engine(db, workspace_id, rows, without)
        up = engine.relation(descendant, ancestor, namer)
        down = engine.relation(ancestor, descendant, namer)
        elder, younger = names[ancestor]["display_name"], names[descendant]["display_name"]
        if language is RelationLanguage.UK:
            # Both in the nominative: the app does not decline people's names.
            message = (
                f"{elder} — {up.name if up else '?'}, {younger} — {down.name if down else '?'}"
            )
        else:
            message = f"{elder} is {younger}’s {up.name if up else 'ancestor'}"
        found.append(
            {
                "code": PARTNER_IS_RELATIVE,
                "message": message,
                "family_id": slip_family,
                "ancestor_id": ancestor,
                "descendant_id": descendant,
            }
        )
    return found


__all__ = ["PARTNER_IS_RELATIVE", "family_warnings", "merge_warnings"]
