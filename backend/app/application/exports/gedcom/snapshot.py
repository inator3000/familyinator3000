"""What is exported: the whole archive, read once (``load``)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import clock
from app.application.archive.places import PlaceIndex, load_places
from app.application.exports.gedcom.tables import NO_PART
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
)

# -- what is exported ----------------------------------------------------------------


@dataclass
class Snapshot:
    """Every row of one archive the export writes."""

    workspace_id: UUID
    people: list[Person]
    names: dict[UUID, list[PersonName]]
    families: list[Family]
    children: dict[UUID, list[FamilyChild]]
    child_of: dict[UUID, list[FamilyChild]]
    partner_in: dict[UUID, list[Family]]
    events: dict[UUID, Event]
    participants: dict[UUID, list[EventParticipant]]
    sources: list[Source]
    repositories: list[Repository]
    citations: dict[tuple, list[Citation]]
    media: list[Media]
    links: dict[tuple, list[MediaLink]]
    portrait_links: dict[UUID, tuple[float, float, float, float]]
    missing: list[MissingMedia]
    kept: dict[tuple[str, UUID, UUID], GedcomRecord]
    records: list[GedcomRecord]
    places: PlaceIndex
    # The kept lines of people, families, names, events, citations and photo links merged
    # into another (``part_id`` = the gone id; ``people.merge``).
    merged_kept: dict[tuple[str, UUID], list[GedcomRecord]] = field(default_factory=dict)


MERGED_KINDS = ("person", "family", "name", "event", "citation", "media_link")


async def _all(db: AsyncSession, model, workspace_id: UUID, *order) -> list:
    statement = select(model).where(model.workspace_id == workspace_id)
    return list((await db.execute(statement.order_by(*order))).scalars())


async def load(db: AsyncSession, workspace_id: UUID) -> Snapshot:
    people = await _all(db, Person, workspace_id, Person.id)
    names: dict[UUID, list[PersonName]] = defaultdict(list)
    for row in await _all(db, PersonName, workspace_id, PersonName.position, PersonName.id):
        names[row.person_id].append(row)
    families = await _all(db, Family, workspace_id, Family.id)
    partner_in: dict[UUID, list[Family]] = defaultdict(list)
    for family in families:
        for partner in (family.partner1_id, family.partner2_id):
            if partner is not None:
                partner_in[partner].append(family)
    children: dict[UUID, list[FamilyChild]] = defaultdict(list)
    child_of: dict[UUID, list[FamilyChild]] = defaultdict(list)
    for row in await _all(db, FamilyChild, workspace_id, FamilyChild.position):
        children[row.family_id].append(row)
        child_of[row.child_id].append(row)
    events = {row.id: row for row in await _all(db, Event, workspace_id, Event.id)}
    participants: dict[UUID, list[EventParticipant]] = defaultdict(list)
    for row in await _all(
        db, EventParticipant, workspace_id, EventParticipant.position, EventParticipant.id
    ):
        participants[row.event_id].append(row)
    citations: dict[tuple, list[Citation]] = defaultdict(list)
    for row in await _all(db, Citation, workspace_id, Citation.id):
        citations[_cited(row)].append(row)
    links: dict[tuple, list[MediaLink]] = defaultdict(list)
    for row in await _all(db, MediaLink, workspace_id, MediaLink.position, MediaLink.id):
        links[_linked(row)].append(row)
    portrait_links = {
        row.link_id: (row.crop_x, row.crop_y, row.crop_w, row.crop_h)
        for row in await _all(db, Portrait, workspace_id, Portrait.id)
    }
    kept: dict[tuple[str, UUID, UUID], GedcomRecord] = {}
    merged_kept: dict[tuple[str, UUID], list[GedcomRecord]] = {}
    records = []
    for row in await _all(db, GedcomRecord, workspace_id, GedcomRecord.id):
        if row.kind == "record":
            records.append(row)
        else:
            kept.setdefault((row.kind, row.record_id, row.part_id), row)
            if row.kind in MERGED_KINDS and row.part_id != NO_PART:
                merged_kept.setdefault((row.kind, row.record_id), []).append(row)
    snapshot = Snapshot(
        workspace_id=workspace_id,
        people=people,
        names=names,
        families=families,
        children=children,
        child_of=child_of,
        partner_in=partner_in,
        events=events,
        participants=participants,
        sources=await _all(db, Source, workspace_id, Source.id),
        repositories=await _all(db, Repository, workspace_id, Repository.id),
        citations=citations,
        media=await _all(db, Media, workspace_id, Media.id),
        links=links,
        portrait_links=portrait_links,
        missing=await _all(db, MissingMedia, workspace_id, MissingMedia.id),
        kept=kept,
        records=records,
        merged_kept=merged_kept,
        places=await load_places(db, workspace_id, clock.today()),
    )
    # Plain objects from here on: the response streams after the session ends.
    db.expunge_all()
    await db.rollback()
    return snapshot


def _cited(row: Citation) -> tuple:
    if row.child_id is not None:
        return ("child", row.family_id, row.child_id)
    if row.family_id is not None:
        return ("family", row.family_id)
    if row.event_id is not None:
        return ("event", row.event_id)
    if row.person_name_id is not None:
        return ("name", row.person_name_id)
    return ("person", row.person_id)


def _linked(row: MediaLink) -> tuple:
    for kind in ("person", "event", "source", "family"):
        target = getattr(row, f"{kind}_id")
        if target is not None:
            return (kind, target)
    return ("none", None)
