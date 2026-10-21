"""step links derived from partnerships

Revision ID: 0011_step_links_derived
Revises: 0010_tree_cards
Create Date: 2026-10-21 21:30:00.000000

A child link says how a child belongs to its own parents (birth, adopted, foster,
unknown); a step-parent is a partner of one of the child's parents who is not their
parent, worked out from the families. This migration reshapes every stored ``step``
link that way, then drops ``step`` from the ``relation1`` / ``relation2`` CHECKs.

For each ``family_children`` row, in family then birth order:

- ``step`` to an empty slot becomes ``birth`` (the server default);
- one partner P a line parent (birth/adopted/foster/unknown), the other step: when the
  child is already P's line child in another family the row is deleted ("already
  there"); else it moves into a new family whose only partner is P, one per (source
  family, P), keeping its relation to P and the order ("moved"). The couple's family
  keeps everything else, so the step-parent stays P's partner;
- step to every partner: when each of them is the child's line parent elsewhere or a
  partner of one of the child's line parents, the row is deleted ("derivable
  dropped"); else its step slots become ``foster`` ("kept as foster").

Citations are never deleted: a moved row's go with it, a deleted row's go to the
child's remaining line link to the same parent, else to the child. Only citations
point at a child link (media and events point at families and people). The
``gedcom_records`` ``child`` row of a moved link follows it, of a deleted one goes;
a family made for a link that came from an import is recorded under that import,
so undoing the import still removes everything it made. A source family left with
at most one partner, no children and nothing attached (events, citations, media, a
note) is deleted. One line of counts goes to stdout (the deploy log): no names or ids.

The code is frozen here (no app imports), reads the rows once and never fails on odd
data. SQLite keeps its CHECKs: changing one there means rebuilding the table, whose
DROP cascades through the foreign keys; the app validates. The downgrade restores
the CHECK only: the reshaped rows stay as they are.
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections import defaultdict
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0011_step_links_derived"
down_revision: Union[str, Sequence[str], None] = "0010_tree_cards"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LINE = ("birth", "adopted", "foster", "unknown")
OLD_CHECK = "{column} IN ('birth', 'adopted', 'step', 'foster', 'unknown')"
NEW_CHECK = "{column} IN ('birth', 'adopted', 'foster', 'unknown')"
NO_PART = uuid.UUID(int=0)

_json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
families = sa.table(
    "families",
    sa.column("id", sa.Uuid()),
    sa.column("workspace_id", sa.Uuid()),
    sa.column("partner1_id", sa.Uuid()),
    sa.column("partner2_id", sa.Uuid()),
    sa.column("note", sa.Text()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)
children = sa.table(
    "family_children",
    sa.column("family_id", sa.Uuid()),
    sa.column("child_id", sa.Uuid()),
    sa.column("workspace_id", sa.Uuid()),
    sa.column("position", sa.Integer()),
    sa.column("relation1", sa.String()),
    sa.column("relation2", sa.String()),
)
citations = sa.table(
    "citations",
    sa.column("family_id", sa.Uuid()),
    sa.column("child_id", sa.Uuid()),
    sa.column("person_id", sa.Uuid()),
)
participants = sa.table("event_participants", sa.column("family_id", sa.Uuid()))
media_links = sa.table("media_links", sa.column("family_id", sa.Uuid()))
records = sa.table(
    "gedcom_records",
    sa.column("id", sa.Uuid()),
    sa.column("workspace_id", sa.Uuid()),
    sa.column("import_id", sa.Uuid()),
    sa.column("kind", sa.String()),
    sa.column("record_id", sa.Uuid()),
    sa.column("part_id", sa.Uuid()),
    sa.column("xref", sa.String()),
    sa.column("data", _json),
)


def _new_id() -> uuid.UUID:
    make = getattr(uuid, "uuid7", None)
    return make() if make is not None else uuid.uuid4()


class _Row:
    __slots__ = ("family", "child", "position", "relations")

    def __init__(self, family, child, position, relation1, relation2) -> None:
        self.family = family
        self.child = child
        self.position = position or 0
        self.relations = {1: relation1, 2: relation2}


def upgrade() -> None:
    """Upgrade schema."""
    bind = op.get_bind()
    counts = _reshape(bind)
    print(
        "0011 step links: moved {moved}, already there {already}, derivable dropped "
        "{derivable}, kept as foster {foster}, empty-slot fixed {empty}, families created "
        "{created}, families deleted {deleted}".format(**counts),
        flush=True,
    )
    if bind.dialect.name != "sqlite":
        for column in ("relation1", "relation2"):
            name = f"ck_family_children_{column}"
            op.drop_constraint(name, "family_children", type_="check")
            op.create_check_constraint(name, "family_children", NEW_CHECK.format(column=column))


def downgrade() -> None:
    """Downgrade schema."""
    if op.get_bind().dialect.name != "sqlite":
        for column in ("relation1", "relation2"):
            name = f"ck_family_children_{column}"
            op.drop_constraint(name, "family_children", type_="check")
            op.create_check_constraint(name, "family_children", OLD_CHECK.format(column=column))


def _reshape(bind) -> dict[str, int]:
    counts = dict.fromkeys(
        ("moved", "already", "derivable", "foster", "empty", "created", "deleted"), 0
    )
    stepped = set(
        bind.execute(
            sa.select(children.c.child_id).where(
                sa.or_(children.c.relation1 == "step", children.c.relation2 == "step")
            )
        ).scalars()
    )
    if not stepped:
        return counts

    family_rows = {
        row.id: row
        for row in bind.execute(
            sa.select(
                families.c.id,
                families.c.workspace_id,
                families.c.partner1_id,
                families.c.partner2_id,
                families.c.created_at,
            )
        )
    }

    def partner(family_id, slot):
        row = family_rows.get(family_id)
        if row is None:
            return None
        return row.partner1_id if slot == 1 else row.partner2_id

    partners_of: dict = defaultdict(set)
    for row in family_rows.values():
        if row.partner1_id is not None and row.partner2_id is not None:
            partners_of[row.partner1_id].add(row.partner2_id)
            partners_of[row.partner2_id].add(row.partner1_id)

    # Every link of the children with a step link.
    rows_of: dict = defaultdict(list)
    for row in bind.execute(
        sa.select(
            children.c.family_id,
            children.c.child_id,
            children.c.position,
            children.c.relation1,
            children.c.relation2,
        ).where(children.c.child_id.in_(sorted(stepped, key=str)))
    ):
        if row.family_id in family_rows:
            rows_of[row.child_id].append(
                _Row(row.family_id, row.child_id, row.position, row.relation1, row.relation2)
            )

    child_records: dict = {}
    family_records: dict = {}
    for kind, record_id, part_id, import_id, xref in bind.execute(
        sa.select(
            records.c.kind,
            records.c.record_id,
            records.c.part_id,
            records.c.import_id,
            records.c.xref,
        ).where(records.c.kind.in_(("child", "family")))
    ):
        if kind == "child":
            child_records[(record_id, part_id)] = import_id
        else:
            family_records[record_id] = (import_id, xref)

    now = dt.datetime.now(dt.UTC)
    touched: set = set()

    def write_relations(row: _Row) -> None:
        bind.execute(
            children.update()
            .where(children.c.family_id == row.family, children.c.child_id == row.child)
            .values(relation1=row.relations[1], relation2=row.relations[2])
        )

    def line_links(child, parent, skip: _Row | None = None) -> list[_Row]:
        return [
            row
            for row in rows_of[child]
            if row is not skip
            for slot in (1, 2)
            if partner(row.family, slot) == parent and row.relations[slot] in LINE
        ]

    def drop(row: _Row, parents: list) -> None:
        kept = next((found for p in parents for found in line_links(row.child, p, row)), None)
        match = sa.and_(citations.c.family_id == row.family, citations.c.child_id == row.child)
        if kept is not None:
            bind.execute(citations.update().where(match).values(family_id=kept.family))
        else:
            bind.execute(
                citations.update()
                .where(match)
                .values(family_id=None, child_id=None, person_id=row.child)
            )
        bind.execute(
            children.delete().where(
                children.c.family_id == row.family, children.c.child_id == row.child
            )
        )
        bind.execute(
            records.delete().where(
                records.c.kind == "child",
                records.c.record_id == row.child,
                records.c.part_id == row.family,
            )
        )
        rows_of[row.child].remove(row)
        touched.add(row.family)

    split: dict = {}
    sizes: dict = defaultdict(int)

    def single_family(source, slot, parent):
        key = (source, parent)
        if key in split:
            return split[key]
        family_id = _new_id()
        source_row = family_rows[source]
        bind.execute(
            families.insert().values(
                id=family_id,
                workspace_id=source_row.workspace_id,
                partner1_id=parent if slot == 1 else None,
                partner2_id=parent if slot == 2 else None,
                created_at=now,
                updated_at=now,
            )
        )
        family_rows[family_id] = _Family(
            family_id,
            source_row.workspace_id,
            parent if slot == 1 else None,
            parent if slot == 2 else None,
        )
        split[key] = family_id
        counts["created"] += 1
        return family_id

    def record_split(row: _Row, family_id, source) -> None:
        import_id = child_records.get((row.child, source))
        source_xref = None
        if source in family_records:
            source_import, source_xref = family_records[source]
            import_id = import_id or source_import
        if import_id is None or family_id in family_records:
            return
        family_records[family_id] = (import_id, None)
        bind.execute(
            records.insert().values(
                id=_new_id(),
                workspace_id=family_rows[source].workspace_id,
                import_id=import_id,
                kind="family",
                record_id=family_id,
                part_id=NO_PART,
                xref=None,
                data={"split_from": source_xref or str(source)},
            )
        )

    def order(row: _Row):
        family = family_rows[row.family]
        return (str(family.created_at or ""), str(row.family), row.position, str(row.child))

    pending = sorted((row for found in rows_of.values() for row in found), key=order)

    # Step to an empty slot is birth.
    for row in pending:
        fixed = False
        for slot in (1, 2):
            if row.relations[slot] == "step" and partner(row.family, slot) is None:
                row.relations[slot] = "birth"
                fixed = True
        if fixed:
            counts["empty"] += 1
            write_relations(row)

    for row in pending:
        occupied = [slot for slot in (1, 2) if partner(row.family, slot) is not None]
        steps = [slot for slot in occupied if row.relations[slot] == "step"]
        if not steps:
            continue
        lines = [slot for slot in occupied if slot not in steps]
        if lines:
            slot = lines[0]
            parent = partner(row.family, slot)
            if line_links(row.child, parent, row):
                drop(row, [parent])
                counts["already"] += 1
                continue
            source = row.family
            target = single_family(source, slot, parent)
            relation = row.relations[slot]
            bind.execute(
                children.insert().values(
                    family_id=target,
                    child_id=row.child,
                    workspace_id=family_rows[source].workspace_id,
                    position=sizes[target],
                    relation1=relation if slot == 1 else "birth",
                    relation2=relation if slot == 2 else "birth",
                )
            )
            sizes[target] += 1
            bind.execute(
                citations.update()
                .where(citations.c.family_id == source, citations.c.child_id == row.child)
                .values(family_id=target)
            )
            bind.execute(
                children.delete().where(
                    children.c.family_id == source, children.c.child_id == row.child
                )
            )
            bind.execute(
                records.update()
                .where(
                    records.c.kind == "child",
                    records.c.record_id == row.child,
                    records.c.part_id == source,
                )
                .values(part_id=target)
            )
            record_split(row, target, source)
            if (row.child, source) in child_records:
                child_records[(row.child, target)] = child_records.pop((row.child, source))
            row.family = target
            row.relations = {
                1: relation if slot == 1 else "birth",
                2: relation if slot == 2 else "birth",
            }
            touched.add(source)
            counts["moved"] += 1
            continue
        parents = {
            partner(found.family, s)
            for found in rows_of[row.child]
            for s in (1, 2)
            if partner(found.family, s) is not None and found.relations[s] in LINE
        }
        step_parents = [partner(row.family, slot) for slot in steps]
        if all(sp in parents or partners_of[sp] & parents for sp in step_parents):
            drop(row, step_parents)
            counts["derivable"] += 1
        else:
            for slot in steps:
                row.relations[slot] = "foster"
            write_relations(row)
            counts["foster"] += 1

    counts["deleted"] = _delete_empty(bind, touched, family_rows)
    return counts


class _Family:
    __slots__ = ("id", "workspace_id", "partner1_id", "partner2_id", "created_at")

    def __init__(self, family_id, workspace_id, partner1_id, partner2_id) -> None:
        self.id = family_id
        self.workspace_id = workspace_id
        self.partner1_id = partner1_id
        self.partner2_id = partner2_id
        self.created_at = None


def _delete_empty(bind, touched: set, family_rows: dict) -> int:
    deleted = 0
    for family_id in sorted(touched, key=str):
        family = family_rows[family_id]
        if family.partner1_id is not None and family.partner2_id is not None:
            continue
        attached = (
            sa.select(children.c.child_id).where(children.c.family_id == family_id),
            sa.select(citations.c.family_id).where(citations.c.family_id == family_id),
            sa.select(participants.c.family_id).where(participants.c.family_id == family_id),
            sa.select(media_links.c.family_id).where(media_links.c.family_id == family_id),
            sa.select(families.c.id).where(
                families.c.id == family_id,
                families.c.note.is_not(None),
                families.c.note != "",
            ),
        )
        if any(bind.execute(query.limit(1)).first() is not None for query in attached):
            continue
        bind.execute(
            records.delete().where(records.c.kind == "family", records.c.record_id == family_id)
        )
        bind.execute(families.delete().where(families.c.id == family_id))
        deleted += 1
    return deleted
