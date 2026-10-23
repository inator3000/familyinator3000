"""What is odd about a family but saved all the same (Misaka 19173, B-P3-2).

A person may be made the partner of their own ancestor (old records and imports
hold such things): the family is kept, and every answer that shows it says what
the two are to each other, in the member's relation language, so whoever made it
sees the slip ("як в тому мемі"). Becoming one's own ancestor stays refused
(``family.cycle``).
"""

from __future__ import annotations

from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store, views
from app.application.tree.queries import NAMERS, kinship_engine, tree_settings
from app.contracts.tree import RelationLanguage
from app.domain.graph import FamilyGraph

PARTNER_IS_RELATIVE = "family.partner_is_relative"


async def family_warnings(
    db: AsyncSession, workspace: OperationContext, family_id: UUID
) -> list[dict]:
    workspace_id = workspace.workspace_id
    rows = await store.load_graph(db, workspace_id)
    node = rows.graph.families.get(family_id)
    if node is None or node.partner1_id is None or node.partner2_id is None:
        return []
    one, other = node.partner1_id, node.partner2_id
    if other in rows.graph.ancestors(one):
        ancestor, descendant = other, one
    elif one in rows.graph.ancestors(other):
        ancestor, descendant = one, other
    else:
        return []
    # Named without this partnership, or the nearest name would be "wife".
    without = FamilyGraph(f for f in rows.graph.families.values() if f.id != family_id)
    engine = await kinship_engine(db, workspace_id, rows, without)
    language = (await tree_settings(db, workspace)).relation_language
    namer = NAMERS[language]
    up = engine.relation(descendant, ancestor, namer)
    down = engine.relation(ancestor, descendant, namer)
    names = await views.summaries(db, workspace_id, [ancestor, descendant])
    elder, younger = names[ancestor]["display_name"], names[descendant]["display_name"]
    if language is RelationLanguage.UK:
        # Both in the nominative: the app does not decline people's names.
        message = f"{elder} — {up.name if up else '?'}, {younger} — {down.name if down else '?'}"
    else:
        message = f"{elder} is {younger}’s {up.name if up else 'ancestor'}"
    return [
        {
            "code": PARTNER_IS_RELATIVE,
            "message": message,
            "ancestor_id": ancestor,
            "descendant_id": descendant,
        }
    ]


__all__ = ["PARTNER_IS_RELATIVE", "family_warnings"]
