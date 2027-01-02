"""Merging one person into another: the source's names, events, families, child
links, citations, photos and Home places pass to the target, then the source goes and
its id reads as the target's (``MergedRecord``).

Nothing is lost on the way: an identical name or event is kept once with the
citations of both, different claims stay as competing records (the person page shows
them as a conflict), and two families of the same couple become one, the target's
(its children joined, the other's events moved: the importer's rule). Where the two
say different things about how a child belongs to one of the couple, the target's
family's claim stands unless the member picked the other (``Choices``; the preview
lists them).

A merge with one of an import's people turns that import's undo off
(``imports.changes``). The photos an import named but never got (``MissingMedia``)
follow too: their links name what stays, so a later upload lands there."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.archive import edits, store
from app.domain import duplicates
from app.domain.gedcom.mapping import joined_lines
from app.domain.graph import ChildLink, FamilyGraph, FamilyNode
from db.models import (
    Citation,
    ClosePerson,
    DuplicateDismissal,
    Event,
    Family,
    FamilyChild,
    GedcomRecord,
    HomePerson,
    MediaLink,
    MissingMedia,
    Person,
    Portrait,
    SuggestionDismissal,
    pair_key,
)

# ``gedcom_records``' part of a record's own row.
NO_PART = UUID(int=0)
_NAME_FIELDS = ("type", "given", "patronymic", "surname", "prefix", "suffix", "nickname")
_EVENT_FIELDS = (
    "type",
    "custom_type",
    "date_qualifier",
    "date_calendar",
    "date_start_year",
    "date_start_month",
    "date_start_day",
    "date_end_year",
    "date_end_month",
    "date_end_day",
    "date_phrase",
    "place_id",
    "place_text",
    # The fact itself for an occupation or another attribute: «Teacher» and «Carpenter»
    # in 1920 are two claims.
    "description",
)
_CITATION_FIELDS = ("source_id", "page", "quality", "excerpt", "note")

# (family, child, parent) → the relation picked where a merge's two claims disagree. One
# child and parent can disagree in more than one family, each with its own answer.
Choices = dict[tuple[UUID, UUID, UUID], str]


@dataclass(frozen=True)
class RelationConflict:
    """Two families of one couple, joined, or a duplicate child's two links in one
    family, disagree on how ``child`` belongs to ``parent``: ``kept`` is the claim of the
    target's family (of the target), ``other`` the merged one's. ``family`` is the one
    that stays, ``co_parent`` the parent's partner in it."""

    family: UUID
    child: UUID
    parent: UUID
    co_parent: UUID | None
    kept: str
    other: str


@dataclass(frozen=True)
class Dropped:
    """An answer of the merged person the one that stays does not take, having another:
    ``field`` sex, living, call_name (``about`` the given names) or family_kind (``about``
    the partner)."""

    field: str
    kept: str
    other: str
    about: UUID | str | None = None


@dataclass
class MergeCounts:
    """What a merge did (and a preview would do)."""

    names: int = 0
    names_same: int = 0
    events: int = 0
    events_same: int = 0
    families: int = 0
    families_joined: int = 0
    parents: int = 0
    citations: int = 0
    media: int = 0
    portrait: str = "none"
    biography: str = "none"
    home: int = 0
    # Missing files (an import's, not uploaded yet) whose links pass to what stays.
    missing_media: int = 0
    relation_conflicts: list[RelationConflict] = field(default_factory=list)
    dropped: list[Dropped] = field(default_factory=list)
    # Portraits the source had that the target does not take (their files go after commit).
    dropped_portraits: list[UUID] = field(default_factory=list)


# -- the graph check -----------------------------------------------------------


def merged_graph(
    graph: FamilyGraph, source: UUID, target: UUID, choices: Choices | None = None
) -> FamilyGraph:
    """The family graph as it would be with ``source`` read as ``target``: one family per
    couple (the target's), each child once, with the relation ``choices`` picked where
    two claims disagree. Refuses a self-couple."""

    def swap(person_id: UUID | None) -> UUID | None:
        return target if person_id == source else person_id

    by_pair: dict[str, FamilyNode] = {}
    nodes: dict[UUID, FamilyNode] = {}
    # The target's families first, so a couple keeps the target's.
    ordered = sorted(
        graph.families.values(), key=lambda node: (target not in node.partners, node.order)
    )
    for node in ordered:
        partner1, partner2 = swap(node.partner1_id), swap(node.partner2_id)
        if partner1 is not None and partner1 == partner2:
            raise errors.person_merge_couple()
        children: dict[UUID, ChildLink] = {}
        twin = next((link for link in node.children if link.child_id == source), None)
        for link in node.children:
            child = swap(link.child_id)
            assert child is not None
            if child == target and link.child_id == target and twin is not None:
                # A duplicate child: the target's link, but for what was picked.
                ours = {partner1: link.relation1, partner2: link.relation2}
                theirs = {partner1: twin.relation1, partner2: twin.relation2}
                picked = [
                    theirs[parent]
                    if parent is not None
                    and (choices or {}).get((node.id, target, parent)) == theirs[parent]
                    else ours[parent]
                    for parent in (partner1, partner2)
                ]
                children[child] = ChildLink(child, link.position, *picked)
            else:
                children.setdefault(child, ChildLink(child, link.position, *link_relations(link)))
        key = pair_key(partner1, partner2)
        kept = by_pair.get(key) if key else None
        if kept is not None:
            # The same couple: the first family keeps its slots, the children join it.
            joined = {link.child_id: link for link in kept.children}
            for child, link in children.items():
                relations = {partner1: link.relation1, partner2: link.relation2}
                if child in joined:
                    # A child of both: the kept family's claims, but for what was picked.
                    ours = joined[child]
                    picked = [ours.relation1, ours.relation2]
                    for index, parent in enumerate((kept.partner1_id, kept.partner2_id)):
                        theirs = relations.get(parent)
                        if theirs is None:
                            continue
                        if (choices or {}).get((kept.id, child, parent)) == theirs:
                            picked[index] = theirs
                    joined[child] = ChildLink(child, ours.position, *picked)
                    continue
                joined[child] = ChildLink(
                    child,
                    link.position,
                    relations.get(kept.partner1_id, "birth"),
                    relations.get(kept.partner2_id, "birth"),
                )
            merged = FamilyNode(
                id=kept.id,
                partner1_id=kept.partner1_id,
                partner2_id=kept.partner2_id,
                children=tuple(joined.values()),
                order=kept.order,
            )
            nodes[kept.id] = merged
            by_pair[key] = merged  # type: ignore[index]
            continue
        rebuilt = FamilyNode(
            id=node.id,
            partner1_id=partner1,
            partner2_id=partner2,
            children=tuple(children.values()),
            order=node.order,
        )
        nodes[node.id] = rebuilt
        if key:
            by_pair[key] = rebuilt
    return FamilyGraph(nodes.values())


def link_relations(link: ChildLink) -> tuple[str, str]:
    return link.relation1, link.relation2


def _too_many_birth_parents(after: FamilyGraph, target: UUID) -> bool:
    affected = {target, *after.children_ids(target)}
    return any(len(after.birth_parents(person_id)) > 2 for person_id in affected)


def check_merge(
    graph: FamilyGraph, source: UUID, target: UUID, choices: Choices | None = None
) -> None:
    """422 when the merged graph breaks a rule: a person as their own ancestor
    (``person.merge_loop``), as their own partner (``person.merge_couple``), or with
    more than two birth parents (``person.merge_birth_parents``)."""

    if source in graph.ancestors(target) or source in graph.descendants(target):
        raise errors.person_merge_loop()
    after = merged_graph(graph, source, target, choices)
    if after.is_own_ancestor(target):
        raise errors.person_merge_loop()
    for family in after.child_families(target):
        if target in family.partners:
            raise errors.person_merge_loop()
    if _too_many_birth_parents(after, target):
        # Only the ways out that exist: a pick to take back, a swap the graph can take.
        exits = ["the other answer"] if choices else []
        if not _too_many_birth_parents(merged_graph(graph, target, source), source):
            exits.append("keeping the other person")
        raise errors.person_merge_parents(exits)


# -- moving rows ---------------------------------------------------------------


def _same(row, other, fields: tuple[str, ...]) -> bool:
    return all((getattr(row, key) or None) == (getattr(other, key) or None) for key in fields)


class Merger:
    def __init__(
        self,
        db: AsyncSession,
        workspace_id: UUID,
        source: Person,
        target: Person,
        choices: Choices | None,
        actor_id: UUID,
    ):
        self.actor_id = actor_id
        self.choices = choices or {}
        self.db = db
        self.workspace_id = workspace_id
        self.source = source
        self.target = target
        self.counts = MergeCounts()
        self.touched_families: set[UUID] = set()
        # Events whose note, people or sources the merge changed.
        self.edited_events: set[UUID] = set()
        self.relatives: set[UUID] = set()
        # What goes and what it reads as now: ("person" | "family" | "event", id) → id.
        self.gone: dict[tuple[str, UUID], UUID] = {}

    def _opts(self) -> dict:
        return {"synchronize_session": False}

    async def _citations(self, **where) -> list[Citation]:
        statement = select(Citation).where(Citation.workspace_id == self.workspace_id)
        for column, value in where.items():
            column_ = getattr(Citation, column)
            statement = statement.where(column_.is_(None) if value is None else column_ == value)
        return list(
            (
                await self.db.execute(
                    statement.order_by(Citation.created_at, Citation.id).execution_options(
                        populate_existing=True
                    )
                )
            ).scalars()
        )

    async def move_citations(self, old: dict, new: dict) -> int:
        """Re-target the citations of one fact to another. One the target already has
        (the same source, page, quality, excerpt and note) is kept once, the target's."""

        moving = await self._citations(**old)
        if not moving:
            return 0
        kept = await self._citations(**new)
        moved = 0
        for citation in moving:
            twin = next((row for row in kept if _same(row, citation, _CITATION_FIELDS)), None)
            if twin is not None:
                await self.carry_beside("citation", citation.id, twin.id)
                await self.db.delete(citation)
                continue
            for column, value in new.items():
                setattr(citation, column, value)
            kept.append(citation)
            moved += 1
        await self.db.flush()
        return moved

    # names --------------------------------------------------------------------

    async def names(self) -> None:
        found = await store.load_names(self.db, self.workspace_id, {self.source.id, self.target.id})
        theirs = found.get(self.target.id, [])
        position = max((name.position for name in theirs), default=-1) + 1
        for name in found.get(self.source.id, []):
            twin = next((row for row in theirs if _same(row, name, _NAME_FIELDS)), None)
            if twin is None:
                name.person_id = self.target.id
                name.position = position
                position += 1
                self.counts.names += 1
                theirs.append(name)
                continue
            self.counts.names_same += 1
            keep, drop = twin, name
            keep.note = store.joined_text(keep.note, drop.note)
            # Same given names: either's Goes by fits the one kept.
            if keep.call_name and drop.call_name and keep.call_name != drop.call_name:
                self.counts.dropped.append(
                    Dropped("call_name", keep.call_name, drop.call_name, keep.given)
                )
            keep.call_name = keep.call_name or drop.call_name
            await self.db.flush()
            await self.move_citations({"person_name_id": drop.id}, {"person_name_id": keep.id})
            await self.carry_beside("name", drop.id, keep.id)
            await self.db.delete(drop)
        await self.db.flush()

    # events -------------------------------------------------------------------

    async def absorb_event(self, keep: Event, drop: Event) -> None:
        """``drop`` and ``keep`` are the same event (``_EVENT_FIELDS``, description
        included): one row, with the citations, media, participants and notes of both."""

        keep.note = store.joined_text(keep.note, drop.note)
        await self.move_citations({"event_id": drop.id}, {"event_id": keep.id})
        await self._move_media("event_id", drop.id, keep.id)
        await self.carry_beside("event", drop.id, keep.id)
        participants = await store.event_participants(
            self.db, self.workspace_id, {keep.id, drop.id}
        )
        present = {(row.person_id, row.family_id) for row in participants.get(keep.id, [])}
        position = max((row.position for row in participants.get(keep.id, [])), default=-1) + 1
        for row in participants.get(drop.id, []):
            if (row.person_id, row.family_id) in present:
                continue
            present.add((row.person_id, row.family_id))
            row.event_id, row.position = keep.id, position
            position += 1
        await self.db.flush()
        await self.db.execute(
            delete(Event).where(Event.workspace_id == self.workspace_id, Event.id == drop.id),
            execution_options=self._opts(),
        )
        self.gone[("event", drop.id)] = keep.id
        self.edited_events.add(keep.id)

    async def _move_participations(self, column: str, old: UUID, new: UUID, *, count: bool) -> None:
        """Every event of ``old`` (a person or a family) becomes ``new``'s; an event
        ``new`` already takes part in keeps one row (a principal's), and an event the
        same as one of ``new``'s (type, date, place, description) becomes that one."""

        key = {"person_id": "person_ids", "family_id": "family_ids"}[column]
        mine = await store.load_participations(self.db, self.workspace_id, **{key: {new}})
        theirs = await store.load_participations(self.db, self.workspace_id, **{key: {old}})
        in_event = {item.event.id: item.participant for item in mine}
        principal = [item.event for item in mine if item.participant.role == "principal"]
        for item in theirs:
            event, participant = item.event, item.participant
            self.edited_events.add(event.id)
            present = in_event.get(event.id)
            if present is not None:
                if participant.role == "principal" and present.role != "principal":
                    present.role = "principal"
                await self.db.delete(participant)
                continue
            twin = None
            if participant.role == "principal":
                twin = next(
                    (other for other in principal if _same(other, event, _EVENT_FIELDS)), None
                )
            if twin is None:
                setattr(participant, column, new)
                in_event[event.id] = participant
                if participant.role == "principal":
                    principal.append(event)
                if count:
                    self.counts.events += 1
                continue
            if count:
                self.counts.events_same += 1
            await self.db.delete(participant)
            await self.db.flush()
            await self.absorb_event(twin, event)
        await self.db.flush()

    # media --------------------------------------------------------------------

    async def _move_media(self, column: str, old: UUID, new: UUID) -> int:
        rows = list(
            (
                await self.db.execute(
                    select(MediaLink)
                    .where(
                        MediaLink.workspace_id == self.workspace_id,
                        getattr(MediaLink, column).in_({old, new}),
                    )
                    .order_by(MediaLink.position, MediaLink.id)
                    .execution_options(populate_existing=True)
                )
            ).scalars()
        )
        kept = {row.media_id: row for row in rows if getattr(row, column) == new}
        position = max((row.position for row in kept.values()), default=-1) + 1
        moved = 0
        for row in rows:
            if getattr(row, column) != old:
                continue
            twin = kept.get(row.media_id)
            if twin is None:
                setattr(row, column, new)
                row.position = position
                position += 1
                kept[row.media_id] = row
                moved += 1
                continue
            if twin.region_x is None and row.region_x is not None:
                twin.region_x, twin.region_y = row.region_x, row.region_y
                twin.region_w, twin.region_h = row.region_w, row.region_h
            await self.db.execute(
                update(Portrait)
                .where(Portrait.workspace_id == self.workspace_id, Portrait.link_id == row.id)
                .values(link_id=twin.id),
                execution_options=self._opts(),
            )
            await self.carry_beside("media_link", row.id, twin.id)
            await self.db.delete(row)
        await self.db.flush()
        return moved

    async def portrait_and_media(self) -> None:
        portraits = {
            row.person_id: row
            for row in (
                await self.db.execute(
                    select(Portrait)
                    .where(
                        Portrait.workspace_id == self.workspace_id,
                        Portrait.person_id.in_({self.source.id, self.target.id}),
                    )
                    .execution_options(populate_existing=True)
                )
            ).scalars()
        }
        theirs = portraits.get(self.source.id)
        if self.target.id in portraits:
            self.counts.portrait = "kept"
            if theirs is not None:
                self.counts.dropped_portraits.append(theirs.id)
                await self.db.delete(theirs)
        elif theirs is not None:
            self.counts.portrait = "taken"
            theirs.person_id = self.target.id
        await self.db.flush()
        self.counts.media = await self._move_media("person_id", self.source.id, self.target.id)

    # families -----------------------------------------------------------------

    async def _move_child(self, family_id: UUID, old: UUID, new: UUID, link: FamilyChild) -> bool:
        """The link of ``old`` in the family becomes ``new``'s (once); its citations follow.
        Where ``new`` is a child of the family already, its link stays and any
        disagreement between the two is settled as for two families."""

        twin = await self.db.get(FamilyChild, (family_id, new))
        added = twin is None
        if not added:
            family = await self.db.get(Family, family_id)
            assert family is not None
            self._settle(
                family,
                twin,
                {family.partner1_id: link.relation1, family.partner2_id: link.relation2},
            )
        if added:
            twin = FamilyChild(
                workspace_id=self.workspace_id,
                family_id=family_id,
                child_id=new,
                position=link.position,
                relation1=link.relation1,
                relation2=link.relation2,
            )
            self.db.add(twin)
            await self.db.flush()
        await self.db.execute(
            update(Citation)
            .where(
                Citation.workspace_id == self.workspace_id,
                Citation.family_id == family_id,
                Citation.child_id == old,
            )
            .values(child_id=new),
            execution_options=self._opts(),
        )
        await self.db.delete(link)
        await self.db.flush()
        return added

    async def merge_families(self, keep: Family, drop: Family) -> None:
        """Two families of one couple: ``drop``'s children, events, citations and media
        join ``keep``; ``drop`` goes and reads as ``keep``."""

        slots = {drop.partner1_id: "relation1", drop.partner2_id: "relation2"}
        links = list(
            (
                await self.db.execute(
                    select(FamilyChild)
                    .where(
                        FamilyChild.workspace_id == self.workspace_id,
                        FamilyChild.family_id.in_({keep.id, drop.id}),
                    )
                    .order_by(FamilyChild.position)
                    .execution_options(populate_existing=True)
                )
            ).scalars()
        )
        position = max((x.position for x in links if x.family_id == keep.id), default=-1) + 1
        for link in links:
            if link.family_id != drop.id:
                continue
            twin = next(
                (x for x in links if x.family_id == keep.id and x.child_id == link.child_id), None
            )
            relation = {self._swap(partner): getattr(link, slot) for partner, slot in slots.items()}
            if twin is not None:
                self._settle(keep, twin, relation)
            else:
                twin = FamilyChild(
                    workspace_id=self.workspace_id,
                    family_id=keep.id,
                    child_id=link.child_id,
                    position=position,
                    relation1=relation.get(keep.partner1_id, link.relation1),
                    relation2=relation.get(keep.partner2_id, link.relation2),
                )
                position += 1
                self.db.add(twin)
                links.append(twin)
                await self.db.flush()
            await self.db.execute(
                update(Citation)
                .where(
                    Citation.workspace_id == self.workspace_id,
                    Citation.family_id == drop.id,
                    Citation.child_id == link.child_id,
                )
                .values(family_id=keep.id),
                execution_options=self._opts(),
            )
            await self.db.delete(link)
            await self.db.flush()
        await self.move_citations(
            {"family_id": drop.id, "child_id": None}, {"family_id": keep.id, "child_id": None}
        )
        await self._move_participations("family_id", drop.id, keep.id, count=False)
        await self._move_media("family_id", drop.id, keep.id)
        keep.note = store.joined_text(keep.note, drop.note)
        self._join_kind(keep, drop)
        await store.redirect(self.db, self.workspace_id, "family", drop.id, keep.id)
        await self.carry_kept("family", drop.id, keep.id)
        await self.db.execute(
            delete(Family).where(Family.workspace_id == self.workspace_id, Family.id == drop.id),
            execution_options=self._opts(),
        )
        self.gone[("family", drop.id)] = keep.id
        self.touched_families.add(keep.id)
        await self.db.flush()

    def _join_kind(self, keep: Family, drop: Family) -> None:
        """Married if either family says so, as the import joins them; else the one known."""

        kinds = {keep.kind, drop.kind} - {"unknown"}
        if len(kinds) == 2:
            partner = next(
                (x for x in (keep.partner1_id, keep.partner2_id) if x != self.target.id), None
            )
            self.counts.dropped.append(Dropped("family_kind", "married", "partners", partner))
            keep.kind = "married"
        elif kinds:
            (keep.kind,) = kinds

    def _settle(self, keep: Family, twin: FamilyChild, relation: dict) -> None:
        """A child with two links: where the merged one (``relation``, by parent) says
        otherwise than ``twin``, which stays, the disagreement is listed and the member's
        choice, if any, stands."""

        for slot, parent, co_parent in (
            (1, keep.partner1_id, keep.partner2_id),
            (2, keep.partner2_id, keep.partner1_id),
        ):
            ours, theirs = getattr(twin, f"relation{slot}"), relation.get(parent)
            if parent is None or theirs is None or ours == theirs:
                continue
            self.counts.relation_conflicts.append(
                RelationConflict(keep.id, twin.child_id, parent, co_parent, ours, theirs)
            )
            if self.choices.get((keep.id, twin.child_id, parent)) == theirs:
                setattr(twin, f"relation{slot}", theirs)

    def _swap(self, person_id: UUID | None) -> UUID | None:
        return self.target.id if person_id == self.source.id else person_id

    async def families(self, rows: store.GraphRows) -> None:
        source, target = self.source.id, self.target.id
        by_pair = {family.pair_key: family for family in rows.families.values() if family.pair_key}
        for family in list(rows.families.values()):
            if source not in (family.partner1_id, family.partner2_id):
                continue
            other = family.partner2_id if family.partner1_id == source else family.partner1_id
            self.relatives.add(other)  # type: ignore[arg-type]
            key = pair_key(target, other)
            kept = by_pair.get(key) if key else None
            if kept is not None and kept.id != family.id:
                await self.merge_families(kept, family)
                self.counts.families_joined += 1
                continue
            family.set_partners(self._swap(family.partner1_id), self._swap(family.partner2_id))
            if family.pair_key:
                by_pair[family.pair_key] = family
            self.touched_families.add(family.id)
            self.counts.families += 1
        await self.db.flush()
        # The source as a child: the target is that child, once.
        for link in list(
            (
                await self.db.execute(
                    select(FamilyChild)
                    .where(
                        FamilyChild.workspace_id == self.workspace_id,
                        FamilyChild.child_id == source,
                    )
                    .execution_options(populate_existing=True)
                )
            ).scalars()
        ):
            family_id = link.family_id
            await self._move_child(family_id, source, target, link)
            self.touched_families.add(family_id)
            self.counts.parents += 1

    # the rest -----------------------------------------------------------------

    @staticmethod
    def _join_child_lines(target: GedcomRecord, other: GedcomRecord) -> None:
        """One FAMC per child and family. Keep the survivor's pedigree hints and
        combine extensions only within each file's pointer namespace."""
        data, source = target.data or {}, other.data or {}
        own = str(target.import_id)
        groups = dict(data.get("merged_ext", {}))
        groups[own] = data.get("ext", [])
        for scope, lines in {
            **source.get("merged_ext", {}),
            str(other.import_id): source.get("ext", []),
        }.items():
            if lines:
                groups[scope] = joined_lines(groups.get(scope, []), lines)
        target.data = {**data, "ext": groups.pop(own), "merged_ext": groups}

    async def carry_kept(self, kind: str, old: UUID, new: UUID) -> None:
        """The GEDCOM lines kept on ``old`` (``gedcom_records``) pass to ``new``, so the
        export still writes them, each row with the import its pointers read in. ``old``'s
        row joins ``new``'s beside its own (``part_id = old``): it never becomes ``new``'s
        own row, so ``new`` never reads as made by ``old``'s import (a cancel or an undo of
        that import leaves it). Child links either follow or join an existing link."""

        rows = list(
            (
                await self.db.execute(
                    select(GedcomRecord).where(
                        GedcomRecord.workspace_id == self.workspace_id,
                        GedcomRecord.kind.in_((kind, "child")),
                        or_(GedcomRecord.record_id == old, GedcomRecord.part_id == old),
                    )
                )
            ).scalars()
        )
        held = {(row.kind, row.record_id, row.part_id): row for row in rows}
        held |= {
            (row.kind, row.record_id, row.part_id): row
            for row in await self.db.scalars(
                select(GedcomRecord).where(
                    GedcomRecord.workspace_id == self.workspace_id,
                    GedcomRecord.kind.in_((kind, "child")),
                    or_(GedcomRecord.record_id == new, GedcomRecord.part_id == new),
                )
            )
        }
        for row in rows:
            if row.kind == kind:
                if row.record_id != old:
                    continue
                key = (kind, new, old if row.part_id == NO_PART else row.part_id)
            elif kind == "person" and row.record_id == old:
                key = ("child", new, row.part_id)
            elif kind == "family" and row.part_id == old:
                key = ("child", row.record_id, new)
            else:
                continue
            if key in held:
                if row.kind == "child":
                    self._join_child_lines(held[key], row)
                continue
            held[key] = row
            row.record_id, row.part_id = key[1], key[2]
        await self.db.flush()

    async def missing_media(self) -> None:
        """The links of missing files to what went name what it reads as now. A file
        shown with both keeps the link of what stays, its empty crop or kept lines
        filled from the other's; the merged person's primary mark passes only to a
        survivor that has no portrait and no primary file of its own (as
        ``portrait_and_media`` keeps the target's portrait)."""

        rows = list(
            (
                await self.db.execute(
                    select(MissingMedia).where(MissingMedia.workspace_id == self.workspace_id)
                )
            ).scalars()
        )
        target = str(self.target.id)
        has_primary = self.counts.portrait == "kept" or any(
            link.get("primary") and (link.get("target"), link.get("id")) == ("person", target)
            for row in rows
            for link in row.links or []
        )
        for row in rows:
            links: list[dict] = []
            moved_at: set[int] = set()  # indexes in ``links`` of moved links
            changed = False
            for link in row.links or []:
                link = dict(link)
                try:
                    new = self.gone.get((str(link.get("target")), UUID(str(link.get("id")))))
                except ValueError:
                    new = None
                if new is not None:
                    changed = True
                    link["id"] = str(new)
                    if link["target"] == "person" and has_primary:
                        link.pop("primary", None)
                key = (link.get("target"), link.get("id"))
                at = next(
                    (
                        i
                        for i, x in enumerate(links)
                        if (x.get("target"), x.get("id")) == key and (new or i in moved_at)
                    ),
                    None,
                )
                if at is None:
                    if new is not None:
                        moved_at.add(len(links))
                    links.append(link)
                    continue
                keep, other = links[at], link
                if at in moved_at and new is None:
                    # What stays had its own link: that one wins.
                    keep, other = link, links[at]
                    links[at] = keep
                    moved_at.discard(at)
                for name in ("crop", "data"):
                    if keep.get(name) is None and other.get(name) is not None:
                        keep[name] = other[name]
                if other.get("primary"):
                    keep["primary"] = True
            if changed:
                row.links = links
                self.counts.missing_media += 1
        await self.db.flush()

    async def carry_beside(self, kind: str, old: UUID, new: UUID) -> None:
        """A name, event, citation or photo link that becomes one with ``new``: its kept
        GEDCOM lines join ``new``'s beside its own (``part_id = old``), as ``carry_kept``
        does for a person, so the export still writes them."""

        rows = list(
            (
                await self.db.execute(
                    select(GedcomRecord).where(
                        GedcomRecord.workspace_id == self.workspace_id,
                        GedcomRecord.kind == kind,
                        GedcomRecord.record_id.in_((old, new)),
                    )
                )
            ).scalars()
        )
        held = {(row.record_id, row.part_id) for row in rows}
        for row in rows:
            if row.record_id != old:
                continue
            key = (new, old if row.part_id == NO_PART else row.part_id)
            if key in held:
                continue
            held.add(key)
            row.record_id, row.part_id = key
        await self.db.flush()

    async def dismissals(self) -> None:
        """A pair answered "Not a duplicate" with the source holds for the target too
        (the pair of the two merged goes with the source), and so does a suggestion
        answered "Not needed" for the source."""

        source, target = self.source.id, self.target.id
        rows = (
            await self.db.execute(
                select(DuplicateDismissal).where(
                    DuplicateDismissal.workspace_id == self.workspace_id,
                    (DuplicateDismissal.person1_id == source)
                    | (DuplicateDismissal.person2_id == source),
                )
            )
        ).scalars()
        for row in list(rows):
            other = row.person2_id if row.person1_id == source else row.person1_id
            if other == target:
                continue
            first, second = duplicates.pair(target, other)
            if await self.db.get(DuplicateDismissal, (self.workspace_id, first, second)) is None:
                self.db.add(
                    DuplicateDismissal(
                        workspace_id=self.workspace_id, person1_id=first, person2_id=second
                    )
                )
        kinds = (
            await self.db.execute(
                select(SuggestionDismissal.kind).where(
                    SuggestionDismissal.workspace_id == self.workspace_id,
                    SuggestionDismissal.person_id == source,
                )
            )
        ).scalars()
        for kind in list(kinds):
            if await self.db.get(SuggestionDismissal, (self.workspace_id, target, kind)) is None:
                self.db.add(
                    SuggestionDismissal(workspace_id=self.workspace_id, person_id=target, kind=kind)
                )
        await self.db.flush()

    async def close_family(self, source: UUID, target: UUID) -> None:
        """Every member's Close family follows the person who stays: a member who had
        both keeps one row."""

        mine = ClosePerson.workspace_id == self.workspace_id
        await self.db.execute(
            delete(ClosePerson).where(
                mine,
                ClosePerson.person_id == source,
                ClosePerson.user_id.in_(
                    select(ClosePerson.user_id).where(mine, ClosePerson.person_id == target)
                ),
            ),
            execution_options=self._opts(),
        )
        await self.db.execute(
            update(ClosePerson)
            .where(mine, ClosePerson.person_id == source)
            .values(person_id=target),
            execution_options=self._opts(),
        )

    async def person_fields(self) -> None:
        source, target = self.source, self.target
        if target.sex == "unknown":
            target.sex = source.sex
        elif source.sex not in ("unknown", target.sex):
            self.counts.dropped.append(Dropped("sex", target.sex, source.sex))
        if target.living_override is None:
            target.living_override = source.living_override
        elif source.living_override not in (None, target.living_override):
            words = {True: "living", False: "deceased"}
            self.counts.dropped.append(
                Dropped("living", words[target.living_override], words[source.living_override])
            )
        self.counts.biography, target.biography = store.join_texts(
            target.biography, source.biography
        )

    async def run(self) -> MergeCounts:
        db, workspace_id = self.db, self.workspace_id
        source, target = self.source.id, self.target.id
        rows = await store.load_graph(db, workspace_id)
        check_merge(rows.graph, source, target, self.choices)
        self.relatives = (
            set(rows.graph.partner_ids(source))
            | set(rows.graph.children_ids(source))
            | rows.graph.parent_ids(source)
        )
        preferred = {
            (target, item.event.id)
            for item in await store.load_participations(
                db, workspace_id, person_ids={target}, principal_only=True
            )
            if item.participant.preferred
        }
        await self.names()
        await self._move_participations("person_id", source, target, count=True)
        self.counts.citations = await self.move_citations(
            {"person_id": source}, {"person_id": target}
        )
        await self.portrait_and_media()
        await self.families(rows)
        self.counts.home = (
            await db.execute(
                update(HomePerson)
                .where(HomePerson.workspace_id == workspace_id, HomePerson.person_id == source)
                .values(person_id=target),
                execution_options=self._opts(),
            )
        ).rowcount or 0
        await self.close_family(source, target)
        await self.person_fields()
        self.gone[("person", source)] = target
        await self.missing_media()
        await self.dismissals()
        await store.redirect(db, workspace_id, "person", source, target)
        await self.carry_kept("person", source, target)
        await db.execute(
            delete(Person).where(Person.workspace_id == workspace_id, Person.id == source),
            execution_options=self._opts(),
        )
        db.expunge(self.source)
        await store.settle_preferred(db, workspace_id, person_ids={target}, keep=preferred)
        if self.touched_families:
            await store.settle_preferred(db, workspace_id, family_ids=self.touched_families)
        edits.mark_edited(self.target, self.actor_id)
        await store.touch_people(db, workspace_id, self.relatives - {source, target})
        for model, ids in ((Family, self.touched_families), (Event, self.edited_events)):
            await edits.mark_rows_edited(db, workspace_id, model, ids, self.actor_id)
        await db.flush()
        return self.counts


async def merge_people(
    db: AsyncSession,
    workspace_id: UUID,
    source_id: UUID,
    target_id: UUID,
    choices: Choices | None = None,
    *,
    actor_id: UUID,
) -> MergeCounts:
    """Merge ``source_id`` into ``target_id`` inside the caller's transaction (which
    holds the archive lock)."""

    source = await store.get_person(db, workspace_id, source_id)
    target = await store.get_person(db, workspace_id, target_id)
    if source.id == target.id:
        raise errors.person_merge_self()
    return await Merger(db, workspace_id, source, target, choices, actor_id).run()


__all__ = ["Choices", "MergeCounts", "RelationConflict", "merge_people", "merged_graph"]
