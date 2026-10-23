"""Merging one person into another: the source's names, events, families, child
links, citations, photos and Home places pass to the target, then the source goes and
its id reads as the target's (``MergedRecord``).

Nothing is lost on the way: an identical name or event is kept once with the
citations of both, different claims stay as competing records (the person page shows
them as a conflict), and two families of the same couple become one, the target's
(its children joined, the other's events moved: the importer's rule).

Undoing an import afterwards removes only that import's own records: before anything
moves, each imported side's import-made names, events and person citations are
written down as that import's (``gedcom_records`` rows with ``part_id = import_id``), and a
survivor something else was merged into is kept (``imports.runner``)."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.archive import store
from app.domain import duplicates
from app.domain.graph import ChildLink, FamilyGraph, FamilyNode
from db.models import (
    Citation,
    DuplicateDismissal,
    Event,
    Family,
    FamilyChild,
    GedcomImport,
    GedcomRecord,
    HomePerson,
    MediaLink,
    MergedRecord,
    Person,
    PersonName,
    Portrait,
    pair_key,
    utc_now,
)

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
)
_CITATION_FIELDS = ("source_id", "page", "quality", "excerpt", "note")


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
    home: int = 0
    # Portraits the source had that the target does not take (their files go after commit).
    dropped_portraits: list[UUID] = field(default_factory=list)


# -- the graph check -----------------------------------------------------------


def merged_graph(graph: FamilyGraph, source: UUID, target: UUID) -> FamilyGraph:
    """The family graph as it would be with ``source`` read as ``target``: one family per
    couple (the target's), each child once. Refuses a self-couple."""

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
        for link in node.children:
            child = swap(link.child_id)
            assert child is not None
            children.setdefault(child, ChildLink(child, link.position, *link_relations(link)))
        key = pair_key(partner1, partner2)
        kept = by_pair.get(key) if key else None
        if kept is not None:
            # The same couple: the first family keeps its slots, the children join it.
            joined = {link.child_id: link for link in kept.children}
            for child, link in children.items():
                if child in joined:
                    continue
                relations = {partner1: link.relation1, partner2: link.relation2}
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


def check_merge(graph: FamilyGraph, source: UUID, target: UUID) -> None:
    """422 when the merged graph breaks a rule: a person as their own ancestor
    (``person.merge_loop``), as their own partner (``person.merge_couple``), or with
    more than two birth parents (``person.merge_birth_parents``)."""

    if source in graph.ancestors(target) or source in graph.descendants(target):
        raise errors.person_merge_loop()
    after = merged_graph(graph, source, target)
    if after.is_own_ancestor(target):
        raise errors.person_merge_loop()
    for family in after.child_families(target):
        if target in family.partners:
            raise errors.person_merge_loop()
    affected = {target, *after.children_ids(target)}
    if any(len(after.birth_parents(person_id)) > 2 for person_id in affected):
        raise errors.person_merge_parents()


# -- what an import made -------------------------------------------------------


def _made_by(job: GedcomImport, created_at) -> bool:
    """Written by that import's run: its rows are stamped before it finished."""

    return job.finished_at is None or created_at is None or created_at <= job.finished_at


class Marks:
    """Which imports made a name, event or citation the merge moves: ``gedcom_records``
    rows with ``part_id = import_id`` (the importer's own rows of these kinds never have
    it), one per
    import that claims the row. Undoing an import removes a row only when no other live
    import claims it."""

    def __init__(self, db: AsyncSession, workspace_id: UUID) -> None:
        self.db = db
        self.workspace_id = workspace_id
        self.claims: dict[tuple[str, UUID], set[UUID]] = {}
        self.loaded: set[tuple[str, UUID]] = set()
        self.new: set[tuple[str, UUID, UUID]] = set()
        self.jobs: dict[UUID, GedcomImport] = {}

    async def of(self, kind: str, record_id: UUID) -> set[UUID]:
        """The imports that claim the row."""

        key = (kind, record_id)
        if key not in self.loaded:
            self.loaded.add(key)
            found = (
                await self.db.execute(
                    select(GedcomRecord.import_id).where(
                        GedcomRecord.workspace_id == self.workspace_id,
                        GedcomRecord.kind == kind,
                        GedcomRecord.record_id == record_id,
                        GedcomRecord.part_id == GedcomRecord.import_id,
                    )
                )
            ).scalars()
            self.claims.setdefault(key, set()).update(found)
        return self.claims.get(key, set())

    def add(self, kind: str, record_id: UUID, import_ids) -> None:
        for import_id in import_ids:
            self.claims.setdefault((kind, record_id), set()).add(import_id)
            self.new.add((kind, record_id, import_id))

    async def absorb(self, kind: str, drop: UUID, keep: UUID) -> None:
        """``drop`` is kept as ``keep``: an import that claimed it claims ``keep`` too,
        when ``keep`` is an import's as well (one of the member's own claims nothing)."""

        dropped = await self.of(kind, drop)
        kept = await self.of(kind, keep)
        if kept:
            self.add(kind, keep, dropped - kept)

    async def job(self, import_id: UUID) -> GedcomImport:
        if import_id not in self.jobs:
            found = await self.db.get(GedcomImport, import_id)
            assert found is not None
            self.jobs[import_id] = found
        return self.jobs[import_id]

    async def write(self) -> None:
        for kind, record_id, import_id in sorted(self.new, key=str):
            exists = (
                await self.db.execute(
                    select(GedcomRecord.id).where(
                        GedcomRecord.workspace_id == self.workspace_id,
                        GedcomRecord.kind == kind,
                        GedcomRecord.record_id == record_id,
                        GedcomRecord.part_id == import_id,
                    )
                )
            ).first()
            if exists is None:
                self.db.add(
                    GedcomRecord(
                        workspace_id=self.workspace_id,
                        import_id=import_id,
                        kind=kind,
                        record_id=record_id,
                        part_id=import_id,
                        data={"merged": True},
                    )
                )
        await self.db.flush()


async def _first_import(db: AsyncSession, workspace_id: UUID, kind: str, record_id: UUID):
    """The import that made this person or family, unless a merge already wrote down
    what that import made of it (it is a survivor: its rows now mix records)."""

    survivor = (
        await db.execute(
            select(MergedRecord.from_id).where(
                MergedRecord.workspace_id == workspace_id,
                MergedRecord.kind == kind,
                MergedRecord.to_id == record_id,
            )
        )
    ).first()
    if survivor is not None:
        return None
    return (
        await db.execute(
            select(GedcomImport)
            .join(
                GedcomRecord,
                (GedcomRecord.import_id == GedcomImport.id)
                & (GedcomRecord.workspace_id == GedcomImport.workspace_id),
            )
            .where(
                GedcomRecord.workspace_id == workspace_id,
                GedcomRecord.kind == kind,
                GedcomRecord.record_id == record_id,
                GedcomRecord.part_id != GedcomRecord.import_id,
            )
            .limit(1)
        )
    ).scalar_one_or_none()


async def _mark_person(db: AsyncSession, workspace_id: UUID, person_id: UUID, marks: Marks):
    """An imported person's names, its import-made events and citations, written down as
    that import's before anything moves (on its first merge only)."""

    job = await _first_import(db, workspace_id, "person", person_id)
    if job is None:
        return
    marks.jobs[job.id] = job
    for name_id in (
        await db.execute(
            select(PersonName.id).where(
                PersonName.workspace_id == workspace_id, PersonName.person_id == person_id
            )
        )
    ).scalars():
        marks.add("name", name_id, {job.id})
    for item in await store.load_participations(
        db, workspace_id, person_ids={person_id}, principal_only=True
    ):
        if _made_by(job, item.event.created_at):
            marks.add("event", item.event.id, {job.id})
    for citation in (
        await db.execute(
            select(Citation).where(
                Citation.workspace_id == workspace_id, Citation.person_id == person_id
            )
        )
    ).scalars():
        if _made_by(job, citation.created_at):
            marks.add("citation", citation.id, {job.id})


async def _mark_family(db: AsyncSession, workspace_id: UUID, family_id: UUID, marks: Marks):
    job = await _first_import(db, workspace_id, "family", family_id)
    if job is None:
        return
    marks.jobs[job.id] = job
    for item in await store.load_participations(
        db, workspace_id, family_ids={family_id}, principal_only=True
    ):
        if _made_by(job, item.event.created_at):
            marks.add("event", item.event.id, {job.id})
    for citation in (
        await db.execute(
            select(Citation).where(
                Citation.workspace_id == workspace_id,
                Citation.family_id == family_id,
                Citation.child_id.is_(None),
            )
        )
    ).scalars():
        if _made_by(job, citation.created_at):
            marks.add("citation", citation.id, {job.id})


# -- moving rows ---------------------------------------------------------------


def _same(row, other, fields: tuple[str, ...]) -> bool:
    return all((getattr(row, key) or None) == (getattr(other, key) or None) for key in fields)


def _joined_text(kept: str | None, other: str | None) -> str | None:
    if not other or other == kept:
        return kept
    if not kept:
        return other
    return f"{kept}\n\n{other}"


class Merger:
    def __init__(self, db: AsyncSession, workspace_id: UUID, source: Person, target: Person):
        self.db = db
        self.workspace_id = workspace_id
        self.source = source
        self.target = target
        self.counts = MergeCounts()
        self.marks = Marks(db, workspace_id)
        self.touched_families: set[UUID] = set()
        self.relatives: set[UUID] = set()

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

    async def move_citations(self, kind: str, old: dict, new: dict) -> int:
        """Re-target the citations of one fact to another. One the target already has
        (the same source, page, quality, excerpt and note) is kept once: the member's copy
        over an import's, else the target's, claimed by every import that made either.
        A citation an import made on an import-made fact stays that import's."""

        moving = await self._citations(**old)
        if not moving:
            return 0
        kept = await self._citations(**new)
        fact = next(iter(old.values()))
        fact_claims = await self.marks.of(kind, fact) if kind else set()
        moved = 0
        for citation in moving:
            claims = set(await self.marks.of("citation", citation.id))
            for import_id in fact_claims:
                if _made_by(await self.marks.job(import_id), citation.created_at):
                    claims.add(import_id)
            self.marks.add(
                "citation", citation.id, claims - await self.marks.of("citation", citation.id)
            )
            twin = next((row for row in kept if _same(row, citation, _CITATION_FIELDS)), None)
            if twin is not None and (claims or not await self.marks.of("citation", twin.id)):
                await self.marks.absorb("citation", citation.id, twin.id)
                await self.db.delete(citation)
                continue
            if twin is not None:
                # The target's copy is an import's, this one the member's: this one stays.
                kept.remove(twin)
                await self.db.delete(twin)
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
            if await self.marks.of("name", twin.id) and not await self.marks.of("name", name.id):
                # The target's copy came from an import, the source's did not: the
                # source's stays, in the target's place.
                keep, drop = name, twin
                keep.person_id, keep.position = self.target.id, twin.position
                theirs[theirs.index(twin)] = keep
            keep.note = _joined_text(keep.note, drop.note)
            await self.db.flush()
            await self.move_citations(
                "name", {"person_name_id": drop.id}, {"person_name_id": keep.id}
            )
            await self.marks.absorb("name", drop.id, keep.id)
            await self.db.delete(drop)
        await self.db.flush()

    # events -------------------------------------------------------------------

    async def absorb_event(self, keep: Event, drop: Event) -> None:
        """``drop`` and ``keep`` are the same event: one row, with the citations, media,
        participants and words of both."""

        keep.description = keep.description or drop.description
        keep.note = _joined_text(keep.note, drop.note)
        await self.move_citations("event", {"event_id": drop.id}, {"event_id": keep.id})
        await self._move_media("event_id", drop.id, keep.id)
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
        await self.marks.absorb("event", drop.id, keep.id)
        await self.db.execute(
            delete(Event).where(Event.workspace_id == self.workspace_id, Event.id == drop.id),
            execution_options=self._opts(),
        )
        keep.updated_at = utc_now()

    async def _move_participations(self, column: str, old: UUID, new: UUID, *, count: bool) -> None:
        """Every event of ``old`` (a person or a family) becomes ``new``'s; an event
        ``new`` already takes part in keeps one row (a principal's), and an event the
        same as one of ``new``'s (type, date, place) becomes that one."""

        key = {"person_id": "person_ids", "family_id": "family_ids"}[column]
        mine = await store.load_participations(self.db, self.workspace_id, **{key: {new}})
        theirs = await store.load_participations(self.db, self.workspace_id, **{key: {old}})
        in_event = {item.event.id: item.participant for item in mine}
        principal = [item.event for item in mine if item.participant.role == "principal"]
        for item in theirs:
            event, participant = item.event, item.participant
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
            keep, drop = twin, event
            if await self.marks.of("event", twin.id) and not await self.marks.of("event", event.id):
                keep, drop = event, twin
                await self.db.delete(in_event.pop(twin.id))
                await self.db.flush()
                setattr(participant, column, new)
                in_event[event.id] = participant
                principal[principal.index(twin)] = event
            else:
                await self.db.delete(participant)
            await self.db.flush()
            await self.absorb_event(keep, drop)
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
        """The link of ``old`` in the family becomes ``new``'s (once); its citations follow."""

        twin = await self.db.get(FamilyChild, (family_id, new))
        added = twin is None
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
            if twin is None:
                relation = {
                    self._swap(partner): getattr(link, slot) for partner, slot in slots.items()
                }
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
            "", {"family_id": drop.id, "child_id": None}, {"family_id": keep.id, "child_id": None}
        )
        await self._move_participations("family_id", drop.id, keep.id, count=False)
        await self._move_media("family_id", drop.id, keep.id)
        keep.note = _joined_text(keep.note, drop.note)
        if keep.kind == "unknown":
            keep.kind = drop.kind
        await self.redirect("family", drop.id, keep.id)
        await self.db.execute(
            delete(Family).where(Family.workspace_id == self.workspace_id, Family.id == drop.id),
            execution_options=self._opts(),
        )
        keep.updated_at = utc_now()
        self.touched_families.add(keep.id)
        await self.db.flush()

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
                await _mark_family(self.db, self.workspace_id, kept.id, self.marks)
                await _mark_family(self.db, self.workspace_id, family.id, self.marks)
                await self.merge_families(kept, family)
                self.counts.families_joined += 1
                continue
            family.set_partners(self._swap(family.partner1_id), self._swap(family.partner2_id))
            family.updated_at = utc_now()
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

    async def redirect(self, kind: str, old: UUID, new: UUID) -> None:
        """``old`` reads as ``new`` from now on, and so does whatever read as ``old``; the
        row names the imports ``old`` came from."""

        imports = sorted(
            {
                str(import_id)
                for import_id in (
                    await self.db.execute(
                        select(GedcomRecord.import_id).where(
                            GedcomRecord.workspace_id == self.workspace_id,
                            GedcomRecord.kind == kind,
                            GedcomRecord.record_id == old,
                        )
                    )
                ).scalars()
            }
        )

        await self.db.execute(
            update(MergedRecord)
            .where(
                MergedRecord.workspace_id == self.workspace_id,
                MergedRecord.kind == kind,
                MergedRecord.to_id == old,
            )
            .values(to_id=new),
            execution_options=self._opts(),
        )
        self.db.add(
            MergedRecord(
                workspace_id=self.workspace_id,
                kind=kind,
                from_id=old,
                to_id=new,
                imports=imports,
            )
        )
        await self.db.flush()

    async def dismissals(self) -> None:
        """A pair answered "Not a duplicate" with the source holds for the target too
        (the pair of the two merged goes with the source)."""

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
        await self.db.flush()

    async def person_fields(self) -> None:
        source, target = self.source, self.target
        if target.sex == "unknown":
            target.sex = source.sex
        if target.living_override is None:
            target.living_override = source.living_override
        target.biography = _joined_text(target.biography, source.biography)

    async def run(self) -> MergeCounts:
        db, workspace_id = self.db, self.workspace_id
        source, target = self.source.id, self.target.id
        rows = await store.load_graph(db, workspace_id)
        check_merge(rows.graph, source, target)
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
        for person_id in (source, target):
            await _mark_person(db, workspace_id, person_id, self.marks)

        await self.names()
        await self._move_participations("person_id", source, target, count=True)
        self.counts.citations = await self.move_citations(
            "", {"person_id": source}, {"person_id": target}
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
        await self.person_fields()
        await self.dismissals()
        await self.marks.write()
        await self.redirect("person", source, target)
        await db.execute(
            delete(Person).where(Person.workspace_id == workspace_id, Person.id == source),
            execution_options=self._opts(),
        )
        db.expunge(self.source)
        await store.settle_preferred(db, workspace_id, person_ids={target}, keep=preferred)
        if self.touched_families:
            await store.settle_preferred(db, workspace_id, family_ids=self.touched_families)
        self.target.updated_at = utc_now()
        await store.touch_people(db, workspace_id, self.relatives - {source, target})
        await store.touch_families(db, workspace_id, self.touched_families)
        await db.flush()
        return self.counts


async def merge_people(
    db: AsyncSession, workspace_id: UUID, source_id: UUID, target_id: UUID
) -> MergeCounts:
    """Merge ``source_id`` into ``target_id`` inside the caller's transaction (which
    holds the archive lock)."""

    source = await store.get_person(db, workspace_id, source_id)
    target = await store.get_person(db, workspace_id, target_id)
    if source.id == target.id:
        raise errors.person_merge_self()
    return await Merger(db, workspace_id, source, target).run()


__all__ = ["MergeCounts", "merge_people", "merged_graph"]
