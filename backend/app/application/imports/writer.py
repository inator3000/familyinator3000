"""Writing a mapped GEDCOM file into the archive, in steps that commit.

The steps run in a fixed order (repositories, media, sources, people,
families, then the links that need both: participants, media nobody
uploaded, portraits) and each chunk commits with the import's progress, so
a run that stops leaves the chunks before it complete. Every record a chunk
writes is listed in ``gedcom_records`` in that same transaction: a later
attempt rebuilds the xref → id maps from those rows and carries on after
``done``. The plan (which families merge, which child links break a rule)
is computed from the file alone, so every attempt makes the same choices.
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import unquote
from uuid import UUID

import anyio
from inator_backend_kit import uuid7
from inator_backend_kit.errors import ApplicationError
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store
from app.application.imports import package as packages
from app.application.imports.places import Resolver
from app.application.media import decode
from app.domain import names as name_rules
from app.domain.dates import GenealogicalDate
from app.domain.dates import gedcom as gedcom_date
from app.domain.gedcom import mapping
from app.domain.gedcom.mapping import CitationRec, EventRec, Kept, MediaRef
from app.ports.files import FileLimits, FileStore, Variant
from db.models import (
    Citation,
    Event,
    EventParticipant,
    Family,
    FamilyChild,
    GedcomRecord,
    Media,
    MediaLink,
    MissingMedia,
    Person,
    PersonName,
    Portrait,
    Repository,
    Source,
    SourceCounter,
    pair_key,
    utc_now,
)

LOGGER = logging.getLogger(__name__)

NO_PART = UUID(int=0)
PEOPLE_CHUNK = 250
_PERCENT = re.compile(r"%[0-9A-Fa-f]{2}")
FAMILY_CHUNK = 250
SMALL_CHUNK = 100
MEDIA_CHUNK = 10
PORTRAIT_CHUNK = 10
MAX_XREF = 64


class Cancelled(Exception):
    """The user asked the import to stop."""


def date_columns(value: GenealogicalDate | None) -> dict:
    start = value.start if value else None
    end = value.end if value else None
    return {
        "date_qualifier": value.qualifier if value else None,
        "date_calendar": value.calendar if value else None,
        "date_start_year": start.year if start else None,
        "date_start_month": start.month if start else None,
        "date_start_day": start.day if start else None,
        "date_end_year": end.year if end else None,
        "date_end_month": end.month if end else None,
        "date_end_day": end.day if end else None,
        "date_phrase": value.phrase if value else None,
        "date_earliest": value.earliest if value else None,
        "date_latest": value.latest if value else None,
        "date_sort_key": value.sort_key if value else None,
    }


# -- the plan --------------------------------------------------------------------


@dataclass
class ChildPlan:
    xref: str
    relation1: str
    relation2: str
    link: mapping.ChildOf | None
    # Evidence of a step link left out because this link already says it.
    extra_citations: list[CitationRec] = field(default_factory=list)

    def relation_to(self, slot: int) -> str:
        return self.relation1 if slot == 1 else self.relation2

    @property
    def citations(self) -> list[CitationRec]:
        return (self.link.citations if self.link is not None else []) + self.extra_citations


@dataclass
class FamilyPlan:
    family: mapping.FamilyRec
    partner1: str | None
    partner2: str | None
    children: list[ChildPlan]
    # Further FAM records with the same two partners, merged into this one.
    merged: list[mapping.FamilyRec] = field(default_factory=list)
    # A single-parent family made for the children a step link put into the
    # FAM record with this xref (``family`` is then a blank record).
    split_from: str | None = None
    # Evidence of step links left out with no link of the child to the same
    # parent to keep it: cited for the child (xref) in general.
    person_citations: list[tuple[str, list[CitationRec]]] = field(default_factory=list)

    def partner(self, slot: int) -> str | None:
        return self.partner1 if slot == 1 else self.partner2


def plan_families(archive: mapping.Archive) -> tuple[list[FamilyPlan], dict[str, str]]:
    """The families to write and the xref each FAM is written as.

    One family per pair of partners: a second FAM of the same two people is
    merged into the first. Step links are worked into the shape the archive
    keeps (``derive_step_links``). A child link that would make someone their
    own ancestor, a partner of their own parents' family, or give a child a
    third birth parent is left out (and reported).
    """

    report = archive.report
    people = {person.xref: person for person in archive.people}
    links = {
        (person.xref, link.family_xref): link
        for person in archive.people
        for link in person.child_of
    }
    plans: list[FamilyPlan] = []
    by_pair: dict[tuple[str, str], FamilyPlan] = {}
    alias: dict[str, str] = {}
    for family in archive.families:
        partners = (family.partner1, family.partner2)
        if family.partner1 and family.partner2:
            pair = tuple(sorted((family.partner1, family.partner2)))
            first = by_pair.get(pair)  # type: ignore[arg-type]
            if first is not None:
                first.merged.append(family)
                alias[family.xref] = first.family.xref
                report.warn("families_merged", f"{family.xref} → {first.family.xref}")
                for child in family.children:
                    if all(plan.xref != child for plan in first.children):
                        first.children.append(_child_plan(child, family.xref, links))
                continue
        plan = FamilyPlan(
            family=family,
            partner1=partners[0],
            partner2=partners[1],
            children=[_child_plan(child, family.xref, links) for child in family.children],
        )
        if family.partner1 and family.partner2:
            by_pair[tuple(sorted(partners))] = plan  # type: ignore[index]
        plans.append(plan)
        alias[family.xref] = family.xref
    plans = derive_step_links(plans, report)
    # Child links, checked one by one against the graph built so far.
    parents_of: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for plan in plans:
        kept = []
        for child in plan.children:
            if child.xref not in people:
                continue
            problem = _problem(plan, child, parents_of)
            if problem is not None:
                report.warn(problem, f"{child.xref} in {plan.family.xref}")
                continue
            kept.append(child)
            for partner, relation in (
                (plan.partner1, child.relation1),
                (plan.partner2, child.relation2),
            ):
                if partner is not None:
                    parents_of[child.xref].append((partner, relation))
        plan.children = kept
    return plans, alias


def derive_step_links(plans: list[FamilyPlan], report: mapping.Report) -> list[FamilyPlan]:
    """The archive keeps no step links: a child belongs to its own parents, and a
    step-parent is a partner of one of them. Each child link with ``step`` (PEDI
    STEP, ``_FREL`` / ``_MREL Step``) becomes that shape, the way the 0011
    migration reshaped the stored ones:

    - ``step`` to an empty slot is ``birth``;
    - one partner P a line parent, the other step: if the child is already
      P's child in another family the link is left out (``step_link_merged``),
      else it moves into a new family of P alone, P's partner stays P's
      partner (``step_link_split``);
    - step to every partner: left out when each of them is the child's parent
      elsewhere or a partner of one of the child's parents (the marriage says
      it), else their links become ``foster`` (``step_link_foster``).

    Evidence on a link left out moves to the child's link to the same parent,
    else to the child. Returns the plans with the new families after their
    source, without a FAM record this leaves empty (one partner, no children,
    nothing of its own)."""

    rows: dict[str, list[tuple[FamilyPlan, ChildPlan]]] = defaultdict(list)
    partners_of: dict[str, set[str]] = defaultdict(set)
    for plan in plans:
        if plan.partner1 and plan.partner2:
            partners_of[plan.partner1].add(plan.partner2)
            partners_of[plan.partner2].add(plan.partner1)
        for child in plan.children:
            rows[child.xref].append((plan, child))
            for slot in (1, 2):
                if plan.partner(slot) is None and child.relation_to(slot) == "step":
                    setattr(child, f"relation{slot}", "birth")

    def line_links(child: str, parent: str) -> list[ChildPlan]:
        return [
            link
            for plan, link in rows[child]
            for slot in (1, 2)
            if plan.partner(slot) == parent and link.relation_to(slot) != "step"
        ]

    def line_parents(child: str) -> set[str]:
        return {
            plan.partner(slot)  # type: ignore[misc]
            for plan, link in rows[child]
            for slot in (1, 2)
            if plan.partner(slot) is not None and link.relation_to(slot) != "step"
        }

    touched: set[int] = set()

    def leave_out(plan: FamilyPlan, link: ChildPlan, parents: list[str]) -> None:
        plan.children.remove(link)
        touched.add(id(plan))
        rows[link.xref] = [(p, c) for p, c in rows[link.xref] if c is not link]
        if not link.citations:
            return
        kept = next((found for parent in parents for found in line_links(link.xref, parent)), None)
        if kept is not None:
            kept.extra_citations += link.citations
        else:
            plan.person_citations.append((link.xref, link.citations))

    split: dict[tuple[int, str], FamilyPlan] = {}
    after: dict[int, list[FamilyPlan]] = defaultdict(list)
    for plan in list(plans):
        for link in list(plan.children):
            occupied = [slot for slot in (1, 2) if plan.partner(slot) is not None]
            steps = [slot for slot in occupied if link.relation_to(slot) == "step"]
            if not steps:
                continue
            where = f"{link.xref} in {plan.family.xref}"
            lines = [slot for slot in occupied if slot not in steps]
            if lines:
                slot = lines[0]
                parent = plan.partner(slot)
                assert parent is not None
                elsewhere = [
                    found
                    for other, found in rows[link.xref]
                    if other is not plan
                    for other_slot in (1, 2)
                    if other.partner(other_slot) == parent
                    and found.relation_to(other_slot) != "step"
                ]
                if elsewhere:
                    leave_out(plan, link, [parent])
                    report.warn("step_link_merged", where)
                    continue
                single = split.get((id(plan), parent))
                if single is None:
                    single = FamilyPlan(
                        family=mapping.FamilyRec(),
                        partner1=parent if slot == 1 else None,
                        partner2=parent if slot == 2 else None,
                        children=[],
                        split_from=plan.family.xref,
                    )
                    split[(id(plan), parent)] = single
                    after[id(plan)].append(single)
                moved = ChildPlan(
                    link.xref,
                    link.relation_to(slot) if slot == 1 else "birth",
                    link.relation_to(slot) if slot == 2 else "birth",
                    link.link,
                    link.extra_citations,
                )
                plan.children.remove(link)
                touched.add(id(plan))
                single.children.append(moved)
                rows[link.xref] = [
                    (single, moved) if found is link else (other, found)
                    for other, found in rows[link.xref]
                ]
                report.warn("step_link_split", where)
                continue
            parents = line_parents(link.xref)
            step_parents = [plan.partner(slot) for slot in steps]
            if all(
                step_parent in parents or partners_of[step_parent] & parents  # type: ignore[index]
                for step_parent in step_parents
            ):
                leave_out(plan, link, step_parents)  # type: ignore[arg-type]
                report.warn("step_link_merged", where)
            else:
                for slot in steps:
                    setattr(link, f"relation{slot}", "foster")
                report.warn("step_link_foster", where)
    found = [item for plan in plans for item in (plan, *after[id(plan)])]
    # A FAM record left with one partner, no children and nothing of its own (the lone
    # step-parent of Add parent → Step) is not written, as 0011 deletes such families.
    empty = [
        plan
        for plan in found
        if id(plan) in touched
        and not plan.children
        and not plan.merged
        and (plan.partner1 is None or plan.partner2 is None)
        and not (plan.family.events or plan.family.note or plan.family.citations)
        and not (plan.family.media or plan.family.ext)
    ]
    gone = {id(plan) for plan in empty}
    kept = [plan for plan in found if id(plan) not in gone]
    for plan in empty:
        if kept:
            kept[0].person_citations += plan.person_citations
    return kept


def _child_plan(child: str, family_xref: str, links: dict) -> ChildPlan:
    link = links.get((child, family_xref))
    if link is None:
        return ChildPlan(child, "birth", "birth", None)
    return ChildPlan(child, link.relation1, link.relation2, link)


def _problem(plan: FamilyPlan, child: ChildPlan, parents_of: dict) -> str | None:
    partners = {p for p in (plan.partner1, plan.partner2) if p is not None}
    if child.xref in partners:
        return "link_child_is_partner"
    # The child must not be an ancestor of either partner.
    pending = list(partners)
    seen: set[str] = set()
    while pending:
        person = pending.pop()
        if person == child.xref:
            return "link_cycle"
        if person in seen:
            continue
        seen.add(person)
        pending.extend(parent for parent, _ in parents_of.get(person, ()))
    births = {parent for parent, relation in parents_of.get(child.xref, ()) if relation == "birth"}
    for partner, relation in ((plan.partner1, child.relation1), (plan.partner2, child.relation2)):
        if partner is not None and relation == "birth":
            births.add(partner)
    if len(births) > 2:
        return "link_birth_parents"
    return None


# -- the run ------------------------------------------------------------------------


SessionFactory = Callable[[], AsyncSession]
# Called inside a chunk's transaction once its rows are written: counts the
# chunk's units as done, extends the lease, raises ``Cancelled`` if asked.
Progress = Callable[[AsyncSession, int], Awaitable[None]]


@dataclass
class Ids:
    people: dict[str, UUID] = field(default_factory=dict)
    families: dict[str, UUID] = field(default_factory=dict)
    sources: dict[str, UUID] = field(default_factory=dict)
    repositories: dict[str, UUID] = field(default_factory=dict)
    # Media key → id, and the image size of each.
    media: dict[str, UUID] = field(default_factory=dict)
    sizes: dict[UUID, tuple[int, int]] = field(default_factory=dict)
    # Inline source titles → the source made for them.
    inline_sources: dict[str, UUID] = field(default_factory=dict)
    # Missing media key → (row id, its links).
    missing: dict[str, tuple[UUID, list]] = field(default_factory=dict)
    # "<owner xref>#<event index>" → event id, for events with participants.
    events: dict[str, UUID] = field(default_factory=dict)


@dataclass
class Writer:
    session_factory: SessionFactory
    import_id: UUID
    workspace_id: UUID
    actor_id: UUID | None
    read: packages.Read
    store: FileStore
    file_limits: FileLimits
    progress: Progress
    result: dict
    ids: Ids = field(default_factory=Ids)
    resolver: Resolver | None = None
    db: AsyncSession | None = None
    _records: list[dict] = field(default_factory=list)
    _missing_dirty: set[str] = field(default_factory=set)

    @property
    def archive(self) -> mapping.Archive:
        return self.read.archive

    @property
    def stamp(self) -> datetime:
        """The one time every row the run writes carries as ``created_at`` and
        ``updated_at``, kept in the result so a resumed run uses it too: anything else
        on the import's records was written by someone else (``imports.changes``)."""

        if "written_at" not in self.result:
            self.result["written_at"] = utc_now().isoformat()
        return datetime.fromisoformat(self.result["written_at"])

    # -- units ---------------------------------------------------------------

    def steps(self) -> list[tuple[str, list, int, Callable]]:
        archive = self.archive
        plans, self.alias = plan_families(archive)
        self.plans = plans
        return [
            ("repositories", archive.repositories, SMALL_CHUNK, self._repositories),
            ("media", archive.media, MEDIA_CHUNK, self._media),
            ("sources", archive.sources, SMALL_CHUNK, self._sources),
            ("people", archive.people, PEOPLE_CHUNK, self._people),
            ("families", plans, FAMILY_CHUNK, self._families),
            ("participants", [None], 1, self._participants),
            ("missing", [None], 1, self._missing_rest),
            ("portraits", self._portrait_people(), PORTRAIT_CHUNK, self._portraits),
            ("records", archive.other_records, SMALL_CHUNK, self._other_records),
        ]

    @staticmethod
    def total(archive: mapping.Archive) -> int:
        primaries = sum(1 for person in archive.people if any(ref.primary for ref in person.media))
        return (
            len(archive.repositories)
            + len(archive.media)
            + len(archive.sources)
            + len(archive.people)
            + len(plan_families(archive)[0])
            + 2
            + primaries
            + len(archive.other_records)
        )

    async def run(self, done: int) -> None:
        steps = self.steps()
        await self._load_ids()
        # Chunks commit whole and their sizes never change, so ``done``
        # (from an earlier attempt) always ends on a chunk boundary.
        position = 0
        for _name, items, size, write in steps:
            for start in range(0, len(items), size):
                chunk = items[start : start + size]
                position += len(chunk)
                if position <= done:
                    continue
                await write(chunk)

    async def _load_ids(self) -> None:
        async with self.session_factory() as db:
            rows = await db.execute(
                select(
                    GedcomRecord.kind, GedcomRecord.record_id, GedcomRecord.xref, GedcomRecord.data
                ).where(
                    GedcomRecord.workspace_id == self.workspace_id,
                    GedcomRecord.import_id == self.import_id,
                    GedcomRecord.kind.in_(
                        ("person", "family", "source", "repository", "media", "event")
                    ),
                )
            )
            for kind, record_id, xref, data in rows:
                data = data or {}
                # An xref too long for the column waits in ``orig``.
                xref = xref or (data.get("orig") or {}).get("xref")
                if kind == "person" and xref:
                    self.ids.people[xref] = record_id
                elif kind == "family" and xref:
                    self.ids.families[xref] = record_id
                    for merged in (data.get("orig") or {}).get("merged", []):
                        self.ids.families[merged] = record_id
                elif kind == "source":
                    if xref:
                        self.ids.sources[xref] = record_id
                    elif data.get("inline"):
                        self.ids.inline_sources[data["inline"]] = record_id
                elif kind == "repository" and xref:
                    self.ids.repositories[xref] = record_id
                elif kind == "media" and data.get("key"):
                    self.ids.media[data["key"]] = record_id
                elif kind == "event" and data.get("at"):
                    self.ids.events[data["at"]] = record_id
            for media_id, width, height in await db.execute(
                select(Media.id, Media.width, Media.height).where(
                    Media.workspace_id == self.workspace_id,
                    Media.id.in_(list(self.ids.media.values()) or [NO_PART]),
                )
            ):
                if width and height:
                    self.ids.sizes[media_id] = (width, height)
            for row in await db.execute(
                select(MissingMedia.id, MissingMedia.links, MissingMedia.data).where(
                    MissingMedia.workspace_id == self.workspace_id,
                    MissingMedia.import_id == self.import_id,
                )
            ):
                key = (row.data or {}).get("key")
                if key:
                    self.ids.missing[key] = (row.id, list(row.links or []))
            await db.rollback()

    async def _chunk(self, units: int, body: Callable[[AsyncSession], Awaitable[None]]) -> None:
        async with self.session_factory() as db:
            self.db = db
            self._records = []
            self._missing_dirty = set()
            try:
                await store.lock_archive(db, self.workspace_id)
                if self.resolver is None:
                    self.resolver = await Resolver.load(db, self.workspace_id, self.actor_id)
                    self.resolver.stamp = self.stamp
                await body(db)
                for place_id in self.resolver.created:
                    self._record("place", place_id, None, None, {"created": True})
                for place_id, latitude, longitude in self.resolver.coordinated:
                    # Keyed apart from a place's "created" row (part_id).
                    self._record(
                        "place",
                        place_id,
                        None,
                        None,
                        {"coordinates": [latitude, longitude]},
                        part_id=self.import_id,
                    )
                self._count("places_created", len(self.resolver.created))
                self.resolver.created.clear()
                self.resolver.coordinated.clear()
                await self._flush_records(db)
                await self._flush_missing(db)
                await self.progress(db, units)
                await db.commit()
            except BaseException:
                with anyio.CancelScope(shield=True):
                    await db.rollback()
                # Places created in a rolled-back chunk are gone: reload.
                self.resolver = None
                raise
            finally:
                self.db = None

    # -- bookkeeping ------------------------------------------------------------

    def _count(self, key: str, amount: int = 1) -> None:
        self.result[key] = self.result.get(key, 0) + amount

    def _record(
        self,
        kind: str,
        record_id: UUID,
        xref: str | None = None,
        kept: Kept | None = None,
        extra: dict | None = None,
        part_id: UUID = NO_PART,
    ) -> None:
        data = dict(kept.data() or {}) if kept is not None else {}
        if extra:
            data.update(extra)
        if xref is not None and len(xref) > MAX_XREF:
            data.setdefault("orig", {})["xref"] = xref
            xref = None
        if xref is None and not data:
            return
        self._records.append(
            {
                "id": uuid7(),
                "workspace_id": self.workspace_id,
                "import_id": self.import_id,
                "kind": kind,
                "record_id": record_id,
                "part_id": part_id,
                "xref": xref,
                "data": data or None,
            }
        )

    async def _flush_records(self, db: AsyncSession) -> None:
        if self._records:
            await db.execute(insert(GedcomRecord.__table__), self._records)
            self._records = []

    async def _insert(self, db: AsyncSession, model: Any, rows: list[dict]) -> None:
        if rows:
            columns = model.__table__.c
            stamped = {name: self.stamp for name in ("created_at", "updated_at") if name in columns}
            await db.execute(insert(model.__table__), [stamped | row for row in rows])

    def _audit(self) -> dict:
        return {"created_by_id": self.actor_id, "updated_by_id": self.actor_id}

    # -- repositories and sources ---------------------------------------------------

    async def _repositories(self, chunk: list[mapping.RepositoryRec]) -> None:
        async def body(db: AsyncSession) -> None:
            rows = []
            for repo in chunk:
                repo_id = uuid7()
                rows.append(
                    {
                        "id": repo_id,
                        "workspace_id": self.workspace_id,
                        "name": repo.name,
                        "short_name": repo.short_name,
                        "address": repo.address,
                        "url": repo.url,
                        "note": repo.note,
                        **self._audit(),
                    }
                )
                self.ids.repositories[repo.xref] = repo_id
                self._record("repository", repo_id, repo.xref, repo)
            await self._insert(db, Repository, rows)
            self._count("repositories", len(rows))

        await self._chunk(len(chunk), body)

    async def _numbers(self, db: AsyncSession, count: int) -> int:
        """Reserve ``count`` "S" numbers; the first of them."""

        counter = await db.get(SourceCounter, self.workspace_id)
        if counter is None:
            counter = SourceCounter(workspace_id=self.workspace_id, last_number=0)
            db.add(counter)
        first = counter.last_number + 1
        counter.last_number += count
        await db.flush()
        return first

    async def _sources(self, chunk: list[mapping.SourceRec]) -> None:
        async def body(db: AsyncSession) -> None:
            number = await self._numbers(db, len(chunk))
            rows = []
            media_refs = []
            for offset, source in enumerate(chunk):
                source_id = uuid7()
                place_id = await self.resolver.resolve(db, source.place)  # type: ignore[union-attr]
                rows.append(
                    {
                        "id": source_id,
                        "workspace_id": self.workspace_id,
                        "number": number + offset,
                        "title": source.title,
                        "kind": source.kind,
                        "author": source.author,
                        "repository_id": self.ids.repositories.get(source.repository_xref or ""),
                        "call_number": source.call_number,
                        "place_id": place_id,
                        "place_text": source.place.text if source.place else None,
                        "url": source.url,
                        "note": source.note,
                        **date_columns(source.date),
                        **self._audit(),
                    }
                )
                self.ids.sources[source.xref] = source_id
                self._record("source", source_id, source.xref, source)
                media_refs.append((source_id, source.media))
            await self._insert(db, Source, rows)
            links = []
            for source_id, refs in media_refs:
                links += self._media_links(refs, "source_id", source_id)
            await self._insert(db, MediaLink, links)
            self._count("sources", len(rows))

        await self._chunk(len(chunk), body)

    async def _inline_source(self, db: AsyncSession, title: str) -> UUID:
        found = self.ids.inline_sources.get(title)
        if found is not None:
            return found
        source_id = uuid7()
        number = await self._numbers(db, 1)
        await self._insert(
            db,
            Source,
            [
                {
                    "id": source_id,
                    "workspace_id": self.workspace_id,
                    "number": number,
                    "title": title,
                    "kind": "other",
                    **self._audit(),
                }
            ],
        )
        self.ids.inline_sources[title] = source_id
        self._record("source", source_id, None, None, {"inline": title})
        self._count("sources")
        return source_id

    async def _citations(
        self, db: AsyncSession, cites: list[CitationRec], target: dict, rows: list[dict]
    ) -> None:
        for cite in cites:
            if cite.source_xref is not None:
                source_id = self.ids.sources.get(cite.source_xref)
            else:
                source_id = await self._inline_source(db, cite.inline_title or "Source")
            if source_id is None:
                continue
            citation_id = uuid7()
            rows.append(
                {
                    "id": citation_id,
                    "workspace_id": self.workspace_id,
                    "source_id": source_id,
                    "event_id": None,
                    "person_name_id": None,
                    "family_id": None,
                    "child_id": None,
                    "person_id": None,
                    **target,
                    "page": cite.page,
                    "quality": cite.quality,
                    "excerpt": cite.excerpt,
                    "note": cite.note,
                    **self._audit(),
                }
            )
            self._record("citation", citation_id, None, cite)

    # -- media -------------------------------------------------------------------------

    def _source_only_keys(self) -> set[str]:
        archive = self.archive
        elsewhere: set[str] = set()
        for person in archive.people:
            elsewhere.update(ref.key for ref in person.media)
            for event in person.events:
                elsewhere.update(ref.key for ref in event.media)
        for family in archive.families:
            elsewhere.update(ref.key for ref in family.media)
            for event in family.events:
                elsewhere.update(ref.key for ref in event.media)
        sources = {ref.key for source in archive.sources for ref in source.media}
        return sources - elsewhere

    def _media_read(self, item: mapping.MediaRec, scan: bool) -> tuple | None:
        package = self.read.package
        member = package.find(item.path)
        if member is None:
            return None
        try:
            data = package.read(member, self.file_limits.max_bytes)
        except packages.MemberUnreadable as error:
            self.result.setdefault("media_refused", {})[item.key] = str(error)
            return None
        kind = item.kind or ("scan" if scan else "photo")
        try:
            stored = decode.classify(data, kind)
        except ApplicationError:
            try:
                kind = "document"
                stored = decode.classify(data, kind)
            except ApplicationError:
                self.result.setdefault("media_refused", {})[item.key] = "unsupported"
                return None
        if stored.content_type in (decode.PDF_TYPE, decode.TEXT_TYPE) and kind != "document":
            kind = "scan" if scan and stored.content_type == decode.PDF_TYPE else "document"
        return data, stored, kind, member.filename

    async def _media(self, chunk: list[mapping.MediaRec]) -> None:
        if not hasattr(self, "_scan_keys"):
            self._scan_keys = self._source_only_keys()
        prepared = []
        for item in chunk:
            read = await anyio.to_thread.run_sync(
                self._media_read, item, item.key in self._scan_keys
            )
            if read is not None:
                prepared.append((item, *read))
        written: list[UUID] = []
        try:
            files = {}
            for item, data, stored, _kind, _member in prepared:
                media_id = uuid7()
                contents = {Variant.ORIGINAL: data}
                if stored.picture is not None:
                    contents[Variant.THUMBNAIL] = stored.picture.thumbnail
                    contents[Variant.PREVIEW] = stored.picture.preview
                files[item.key] = (media_id, contents)
            for media_id, contents in files.values():
                self.store.check_free_space()
                await anyio.to_thread.run_sync(
                    self.store.write, self.workspace_id, media_id, contents
                )
                written.append(media_id)

            async def body(db: AsyncSession) -> None:
                rows = []
                for item, data, stored, kind, member in prepared:
                    media_id = files[item.key][0]
                    picture = stored.picture
                    place_id = await self.resolver.resolve(db, item.place)  # type: ignore[union-attr]
                    title = item.title or decode.title_from_name(member)
                    rows.append(
                        {
                            "id": media_id,
                            "workspace_id": self.workspace_id,
                            "kind": kind,
                            "title": (title or "Photo")[:500],
                            "description": item.note,
                            "file_name": decode.clean_name(member, kind),
                            "content_type": stored.content_type,
                            "size_bytes": len(data),
                            "sha256": decode.sha256(data),
                            "width": picture.width if picture else None,
                            "height": picture.height if picture else None,
                            **decode.location_columns(stored),
                            "place_id": place_id,
                            **date_columns(item.date),
                            **self._audit(),
                        }
                    )
                    self.ids.media[item.key] = media_id
                    if picture is not None:
                        self.ids.sizes[media_id] = (picture.width, picture.height)
                    self._record(
                        "media",
                        media_id,
                        item.xref,
                        item,
                        {"key": item.key, "path": item.path, "form": item.form},
                    )
                await self._insert(db, Media, rows)
                self._count("media", len(rows))

            await self._chunk(len(chunk), body)
        except BaseException:
            for media_id in written:
                self.ids.media = {k: v for k, v in self.ids.media.items() if v != media_id}
            with anyio.CancelScope(shield=True):
                for media_id in written:
                    await anyio.to_thread.run_sync(self.store.remove, self.workspace_id, media_id)
            raise

    def _region(self, ref: MediaRef, media_id: UUID) -> dict:
        size = self.ids.sizes.get(media_id)
        if ref.crop is None or size is None:
            return {}
        top, left, height, width = ref.crop
        image_w, image_h = size
        x, y = left / image_w, top / image_h
        w, h = min(width / image_w, 1 - x), min(height / image_h, 1 - y)
        if not (0 <= x < 1 and 0 <= y < 1 and w > 0 and h > 0):
            return {}
        return {"region_x": x, "region_y": y, "region_w": w, "region_h": h}

    def _media_links(self, refs: list[MediaRef], column: str, target: UUID) -> list[dict]:
        rows = []
        seen: set[UUID] = set()
        for ref in refs:
            media_id = self.ids.media.get(ref.key)
            if media_id is None:
                self._missing_link(ref, column, target)
                continue
            if media_id in seen:
                continue
            seen.add(media_id)
            link_id = uuid7()
            rows.append(
                {
                    "id": link_id,
                    "workspace_id": self.workspace_id,
                    "media_id": media_id,
                    "person_id": None,
                    "event_id": None,
                    "source_id": None,
                    "family_id": None,
                    column: target,
                    "position": len(rows),
                    "region_x": None,
                    "region_y": None,
                    "region_w": None,
                    "region_h": None,
                    **(self._region(ref, media_id) if column == "person_id" else {}),
                }
            )
            if ref.ext or ref.orig:
                self._record("media_link", link_id, None, ref)
        return rows

    def _missing_link(self, ref: MediaRef, column: str, target: UUID) -> None:
        item = self._media_item(ref.key)
        if item is None:
            return
        entry = self.ids.missing.get(ref.key)
        if entry is None:
            entry = (uuid7(), [])
            self.ids.missing[ref.key] = entry
            self._missing_new = getattr(self, "_missing_new", set())
            self._missing_new.add(ref.key)
        link = {"target": column.removesuffix("_id"), "id": str(target)}
        if ref.crop is not None:
            link["crop"] = list(ref.crop)
        if ref.primary:
            link["primary"] = True
        if ref.ext or ref.orig:
            link["data"] = ref.data()
        entry[1].append(link)
        self._missing_dirty.add(ref.key)

    def _media_item(self, key: str) -> mapping.MediaRec | None:
        if not hasattr(self, "_media_by_key"):
            self._media_by_key = {item.key: item for item in self.archive.media}
        return self._media_by_key.get(key)

    def _missing_reason(self, item: mapping.MediaRec) -> str:
        refused = self.result.get("media_refused", {}).get(item.key)
        if refused:
            return {"too_large": "too_large", "unsupported": "unsupported"}.get(
                refused, "unreadable"
            )
        member = self.read.package.find(item.path)
        if member is None:
            return "not_in_upload"
        if member.file_size > self.file_limits.max_bytes:
            return "too_large"
        return "unreadable"

    async def _flush_missing(self, db: AsyncSession) -> None:
        new = getattr(self, "_missing_new", set())
        for key in sorted(self._missing_dirty | new):
            row_id, links = self.ids.missing[key]
            if key in new:
                item = self._media_item(key)
                assert item is not None
                await self._insert(
                    db,
                    MissingMedia,
                    [
                        {
                            "id": row_id,
                            "workspace_id": self.workspace_id,
                            "import_id": self.import_id,
                            "path": item.path,
                            "file_key": _file_key(item.path),
                            "title": item.title,
                            "form": (item.form or "")[:32] or None,
                            "reason": self._missing_reason(item),
                            "links": links,
                            "data": {
                                "key": key,
                                "xref": item.xref,
                                **(item.data() or {}),
                                **_media_facts(item),
                            },
                        }
                    ],
                )
                self._count("missing_media")
            else:
                await db.execute(
                    update(MissingMedia.__table__)
                    .where(MissingMedia.id == row_id)
                    .values(links=links)
                )
        self._missing_new = set()
        self._missing_dirty = set()

    async def _missing_rest(self, _chunk: list) -> None:
        """Media nobody points to that were not uploaded still get their entry."""

        async def body(db: AsyncSession) -> None:
            for item in self.archive.media:
                if item.key not in self.ids.media and item.key not in self.ids.missing:
                    self.ids.missing[item.key] = (uuid7(), [])
                    self._missing_new = getattr(self, "_missing_new", set())
                    self._missing_new.add(item.key)

        await self._chunk(1, body)

    # -- events -------------------------------------------------------------------------

    async def _events(
        self,
        db: AsyncSession,
        events: list[EventRec],
        *,
        owner_xref: str,
        column: str,
        target: UUID,
        rows: dict[str, list],
    ) -> None:
        preferred: set[tuple] = set()
        for index, event in enumerate(events):
            event_id = uuid7()
            place_id = await self.resolver.resolve(db, event.place)  # type: ignore[union-attr]
            rows["events"].append(
                {
                    "id": event_id,
                    "workspace_id": self.workspace_id,
                    "type": event.type,
                    "custom_type": event.custom_type if event.type == "custom" else None,
                    "place_id": place_id,
                    "place_text": event.place.text if event.place else None,
                    "description": event.description,
                    "note": event.note,
                    **date_columns(event.date),
                    **self._audit(),
                }
            )
            group = (event.type, (event.custom_type or "").casefold() or None)
            rows["participants"].append(
                {
                    "id": uuid7(),
                    "workspace_id": self.workspace_id,
                    "event_id": event_id,
                    "person_id": target if column == "person_id" else None,
                    "family_id": target if column == "family_id" else None,
                    "role": "principal",
                    "position": 0,
                    "preferred": group not in preferred,
                }
            )
            preferred.add(group)
            await self._citations(db, event.citations, {"event_id": event_id}, rows["citations"])
            rows["links"] += self._media_links(event.media, "event_id", event_id)
            at = f"{owner_xref}#{index}"
            extra = {"at": at} if event.participants else None
            if event.participants:
                self.ids.events[at] = event_id
            self._record("event", event_id, None, event, extra)
            self._count("events")

    # -- people ---------------------------------------------------------------------------

    async def _people(self, chunk: list[mapping.PersonRec]) -> None:
        async def body(db: AsyncSession) -> None:
            rows: dict[str, list] = defaultdict(list)
            for person in chunk:
                person_id = uuid7()
                self.ids.people[person.xref] = person_id
                if "first_person_id" not in self.result:
                    self.result["first_person_id"] = str(person_id)
                rows["people"].append(
                    {
                        "id": person_id,
                        "workspace_id": self.workspace_id,
                        "sex": person.sex,
                        "living_override": person.living,
                        "biography": person.biography,
                        **self._audit(),
                    }
                )
                self._record("person", person_id, person.xref, person)
                for position, name in enumerate(person.names):
                    name_id = uuid7()
                    rows["names"].append(
                        {
                            "id": name_id,
                            "workspace_id": self.workspace_id,
                            "person_id": person_id,
                            "position": position,
                            "type": name.type,
                            "given": name.given,
                            "patronymic": name.patronymic,
                            "surname": name.surname,
                            "prefix": name.prefix,
                            "suffix": name.suffix,
                            "nickname": name.nickname,
                            "note": name.note,
                            "search_key": name_rules.search_key(
                                (name.given, name.patronymic, name.surname, name.nickname)
                            ),
                        }
                    )
                    self._record("name", name_id, None, name)
                    await self._citations(
                        db, name.citations, {"person_name_id": name_id}, rows["name_citations"]
                    )
                await self._events(
                    db,
                    person.events,
                    owner_xref=person.xref,
                    column="person_id",
                    target=person_id,
                    rows=rows,
                )
                await self._citations(
                    db, person.citations, {"person_id": person_id}, rows["citations"]
                )
                rows["links"] += self._media_links(person.media, "person_id", person_id)
            await self._insert(db, Person, rows["people"])
            await self._insert(db, PersonName, rows["names"])
            await self._insert(db, Event, rows["events"])
            await self._insert(db, EventParticipant, rows["participants"])
            await self._insert(db, Citation, rows["citations"] + rows["name_citations"])
            await self._insert(db, MediaLink, rows["links"])
            self._count("people", len(rows["people"]))
            self._count("citations", len(rows["citations"]) + len(rows["name_citations"]))

        await self._chunk(len(chunk), body)

    # -- families -------------------------------------------------------------------------

    async def _families(self, chunk: list[FamilyPlan]) -> None:
        async def body(db: AsyncSession) -> None:
            rows: dict[str, list] = defaultdict(list)
            for plan in chunk:
                family = plan.family
                family_id = uuid7()
                partner1 = self.ids.people.get(plan.partner1 or "")
                partner2 = self.ids.people.get(plan.partner2 or "")
                if plan.split_from is None:
                    self.ids.families[family.xref] = family_id
                for merged in plan.merged:
                    self.ids.families[merged.xref] = family_id
                events = list(family.events) + [e for m in plan.merged for e in m.events]
                kind = family.kind
                if any(m.kind == "married" for m in plan.merged):
                    kind = "married"
                notes = [n for n in [family.note, *(m.note for m in plan.merged)] if n]
                rows["families"].append(
                    {
                        "id": family_id,
                        "workspace_id": self.workspace_id,
                        "partner1_id": partner1,
                        "partner2_id": partner2,
                        "pair_key": pair_key(partner1, partner2),
                        "kind": kind,
                        "note": "\n\n".join(notes)[: mapping.NOTE] if notes else None,
                        **self._audit(),
                    }
                )
                extra = (
                    {"orig": {**family.orig, "merged": [m.xref for m in plan.merged]}}
                    if plan.merged
                    else None
                )
                if plan.split_from is not None:
                    # Made by the import (undo removes it); the export gives it a new xref.
                    extra = {"split_from": plan.split_from}
                self._record("family", family_id, family.xref or None, family, extra)
                for position, child in enumerate(plan.children):
                    child_id = self.ids.people.get(child.xref)
                    if child_id is None:
                        continue
                    rows["children"].append(
                        {
                            "workspace_id": self.workspace_id,
                            "family_id": family_id,
                            "child_id": child_id,
                            "position": position,
                            "relation1": child.relation1,
                            "relation2": child.relation2,
                        }
                    )
                    if child.link is not None:
                        self._record("child", child_id, None, child.link, part_id=family_id)
                    await self._citations(
                        db,
                        child.citations,
                        {"family_id": family_id, "child_id": child_id},
                        rows["child_citations"],
                    )
                for xref, cites in plan.person_citations:
                    child_id = self.ids.people.get(xref)
                    if child_id is not None:
                        await self._citations(db, cites, {"person_id": child_id}, rows["citations"])
                await self._events(
                    db,
                    events,
                    owner_xref=family.xref,
                    column="family_id",
                    target=family_id,
                    rows=rows,
                )
                cites = family.citations + [c for m in plan.merged for c in m.citations]
                await self._citations(db, cites, {"family_id": family_id}, rows["citations"])
                refs = family.media + [r for m in plan.merged for r in m.media]
                rows["links"] += self._media_links(refs, "family_id", family_id)
            await self._insert(db, Family, rows["families"])
            await self._insert(db, FamilyChild, rows["children"])
            await self._insert(db, Event, rows["events"])
            await self._insert(db, EventParticipant, rows["participants"])
            await self._insert(db, Citation, rows["citations"] + rows["child_citations"])
            await self._insert(db, MediaLink, rows["links"])
            self._count("families", len(rows["families"]))
            self._count("citations", len(rows["citations"]) + len(rows["child_citations"]))

        await self._chunk(len(chunk), body)

    # -- participants -----------------------------------------------------------------------

    async def _participants(self, _chunk: list) -> None:
        async def body(db: AsyncSession) -> None:
            rows = []
            owners: list[tuple[str, list[EventRec]]] = [
                (person.xref, person.events) for person in self.archive.people
            ]
            for plan in self.plans:
                events = list(plan.family.events) + [e for m in plan.merged for e in m.events]
                owners.append((plan.family.xref, events))
            for owner, events in owners:
                principal = self.ids.people.get(owner)
                for index, event in enumerate(events):
                    if not event.participants:
                        continue
                    event_id = self.ids.events.get(f"{owner}#{index}")
                    if event_id is None:
                        continue
                    seen = {principal}
                    for position, participant in enumerate(
                        event.participants[: mapping.MAX_PARTICIPANTS], start=1
                    ):
                        person_id = self.ids.people.get(participant.xref)
                        if person_id is None or person_id in seen:
                            self.archive.report.warn(
                                "participant_skipped", f"{owner} {participant.xref}"
                            )
                            continue
                        seen.add(person_id)
                        rows.append(
                            {
                                "id": uuid7(),
                                "workspace_id": self.workspace_id,
                                "event_id": event_id,
                                "person_id": person_id,
                                "family_id": None,
                                "role": participant.role,
                                "position": position,
                                "preferred": False,
                            }
                        )
            await self._insert(db, EventParticipant, rows)
            self._count("participants", len(rows))

        await self._chunk(1, body)

    # -- records of other kinds ------------------------------------------------------

    async def _other_records(self, chunk: list[mapping.Raw]) -> None:
        """Records the archive has no kind for (SUBM, a program's ``_xxx``),
        kept whole for the export."""

        async def body(_db: AsyncSession) -> None:
            for record in chunk:
                self._record("record", uuid7(), record.get("x"), None, {"raw": record})
            self._count("other_records", len(chunk))

        await self._chunk(len(chunk), body)

    # -- portraits ------------------------------------------------------------------------------

    def _portrait_people(self) -> list[tuple[str, MediaRef]]:
        found = []
        for person in self.archive.people:
            ref = next((ref for ref in person.media if ref.primary), None)
            if ref is not None:
                found.append((person.xref, ref))
        return found

    def _portrait_box(self, ref: MediaRef, size: tuple[int, int]) -> decode.Box:
        width, height = size
        if ref.crop is not None:
            top, left, crop_h, crop_w = ref.crop
            side = max(crop_w, crop_h)
            cx, cy = left + crop_w / 2, top + crop_h / 2
        else:
            side = min(width, height)
            cx, cy = width / 2, height / 3 if height > width else height / 2
        side = min(side, width, height)
        x = min(max(cx - side / 2, 0), width - side)
        y = min(max(cy - side / 2, 0), height - side)
        return decode.Box(x / width, y / height, side / width, side / height)

    async def _portraits(self, chunk: list[tuple[str, MediaRef]]) -> None:
        made: list[tuple[UUID, UUID, UUID, decode.Box]] = []
        written: list[UUID] = []
        try:
            for xref, ref in chunk:
                person_id = self.ids.people.get(xref)
                media_id = self.ids.media.get(ref.key)
                size = self.ids.sizes.get(media_id) if media_id else None
                if person_id is None or media_id is None or size is None:
                    continue
                data = await anyio.to_thread.run_sync(
                    self.store.read, self.workspace_id, media_id, Variant.ORIGINAL
                )
                if data is None:
                    continue
                box = self._portrait_box(ref, size)
                if box.w * size[0] < 16:
                    continue
                try:
                    square = await anyio.to_thread.run_sync(decode.portrait, data, box)
                except ApplicationError, OSError, ValueError:
                    self.archive.report.warn("portrait_failed", xref)
                    continue
                portrait_id = uuid7()
                await anyio.to_thread.run_sync(
                    self.store.write, self.workspace_id, portrait_id, {Variant.PORTRAIT: square}
                )
                written.append(portrait_id)
                made.append((portrait_id, person_id, media_id, box))

            async def body(db: AsyncSession) -> None:
                for portrait_id, person_id, media_id, box in made:
                    link_id = (
                        await db.execute(
                            select(MediaLink.id).where(
                                MediaLink.workspace_id == self.workspace_id,
                                MediaLink.media_id == media_id,
                                MediaLink.person_id == person_id,
                            )
                        )
                    ).scalar_one_or_none()
                    if link_id is None:
                        continue
                    await self._insert(
                        db,
                        Portrait,
                        [
                            {
                                "id": portrait_id,
                                "workspace_id": self.workspace_id,
                                "person_id": person_id,
                                "media_id": media_id,
                                "link_id": link_id,
                                "crop_x": box.x,
                                "crop_y": box.y,
                                "crop_w": box.w,
                                "crop_h": box.h,
                            }
                        ],
                    )
                    self._count("portraits")

            await self._chunk(len(chunk), body)
        except BaseException:
            with anyio.CancelScope(shield=True):
                for portrait_id in written:
                    await anyio.to_thread.run_sync(
                        self.store.remove, self.workspace_id, portrait_id
                    )
            raise


def _media_facts(item: mapping.MediaRec) -> dict:
    """What a missing file's record said besides its path, kept for the
    media item it becomes and for the export."""

    facts: dict = {}
    if item.note:
        facts["note"] = item.note
    if item.kind:
        facts["kind"] = item.kind
    if item.date is not None:
        facts["date"] = gedcom_date(item.date)
    if item.place is not None:
        facts["place"] = item.place.text
    return facts


def _file_key(path: str) -> str:
    base = path.replace("\\", "/").rsplit("/", 1)[-1]
    if _PERCENT.search(base):
        # A 7.0 FILE is a URL: ``jos%C3%A9.jpg`` is the file ``josé.jpg``.
        base = unquote(base)
    return base.casefold()[:255]


__all__ = ["Cancelled", "Ids", "Writer", "date_columns", "plan_families"]
