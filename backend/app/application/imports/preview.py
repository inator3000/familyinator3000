"""What an uploaded GEDCOM file holds, measured once for the review screen.

Nothing is written: the counts, the file's program, version and character
set, and what deserves a look before importing (media files missing from
the upload, people who may already be in the archive, conflicting dates,
places to create or match, living people, custom tags that are kept,
dates kept as phrases, broken pointers, lines that could not be read).
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from uuid import UUID

import anyio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.imports import package as packages
from app.application.imports.places import Resolver, preview_places
from app.application.imports.writer import Writer, plan_families
from app.domain import names
from app.domain.gedcom import encoding, mapping
from db.models import (
    Event,
    EventParticipant,
    GedcomImport,
    PersonName,
    User,
)

EXAMPLES = 5
TAG_LIST = 30
ACTIVE = ("queued", "running", "undoing")


def effective_status(job: GedcomImport) -> str:
    """The stored status, except that a job nobody holds or will pick up
    again (its last lease ran out) has failed, or for an undo, not happened."""

    if job.status in ACTIVE and job.available_at is None:
        return "done" if job.job == "undo" else "failed"
    if job.status == "queued" and job.job == "undo":
        return "undoing"
    return job.status


def is_active(job: GedcomImport) -> bool:
    return effective_status(job) in ACTIVE


def _duplicate_key(given: str | None, surname: str | None, year: int | None) -> tuple | None:
    if not (given or surname) or year is None:
        return None
    return (names.fold(given or ""), names.fold(surname or ""), year)


def _birth_year(person: mapping.PersonRec) -> int | None:
    for event in person.events:
        if event.type == "birth" and event.date is not None and event.date.start is not None:
            return event.date.start.year
    return None


async def _archive_keys(db: AsyncSession, workspace_id: UUID) -> dict[tuple, str]:
    years: dict[UUID, int] = {}
    for person_id, year in await db.execute(
        select(EventParticipant.person_id, Event.date_start_year)
        .join(Event, Event.id == EventParticipant.event_id)
        .where(
            Event.workspace_id == workspace_id,
            Event.type == "birth",
            EventParticipant.role == "principal",
            EventParticipant.preferred.is_(True),
            EventParticipant.person_id.is_not(None),
        )
    ):
        if year is not None:
            years[person_id] = year
    found: dict[tuple, str] = {}
    if not years:
        return found
    for person_id, given, patronymic, surname in await db.execute(
        select(
            PersonName.person_id, PersonName.given, PersonName.patronymic, PersonName.surname
        ).where(PersonName.workspace_id == workspace_id, PersonName.position == 0)
    ):
        key = _duplicate_key(given, surname, years.get(person_id))
        if key is not None:
            found.setdefault(key, names.full_name(given, patronymic, surname))
    return found


def _notes(read: packages.Read) -> int:
    count = 0
    pending = list(read.parsed.records)
    while pending:
        node = pending.pop()
        if node.tag in ("NOTE", "SNOTE"):
            count += 1
        pending.extend(node.children)
    return count


def _warnings(report: mapping.Report, read: packages.Read) -> list[dict]:
    out = [
        {"code": code, "count": count, "examples": report.examples.get(code, [])}
        for code, count in report.counts.most_common()
        if code not in ("patronymic_split",)
    ]
    parsed = read.parsed
    if parsed.bad_line_count:
        out.append(
            {
                "code": "unreadable_lines",
                "count": parsed.bad_line_count,
                "examples": [f"line {number}: {text}" for number, text in parsed.bad_lines[:5]],
            }
        )
    if parsed.wrapped_lines:
        out.append({"code": "wrapped_lines", "count": parsed.wrapped_lines, "examples": []})
    if parsed.cut_values:
        out.append({"code": "long_values_cut", "count": parsed.cut_values, "examples": []})
    if parsed.unstorable:
        out.append({"code": "unstorable_characters", "count": parsed.unstorable, "examples": []})
    if read.decoded.replaced:
        out.append(
            {"code": "undecodable_characters", "count": read.decoded.replaced, "examples": []}
        )
    return out


async def measure(
    db: AsyncSession, workspace_id: UUID, read: packages.Read, file_limits_max: int
) -> dict:
    """What the review screen shows. The archive is read here; the counting
    runs in a worker thread, off the event loop."""

    resolver = await Resolver.load(db, workspace_id, None)
    known = await _archive_keys(db, workspace_id)
    return await anyio.to_thread.run_sync(_measure, read, resolver, known, file_limits_max)


def _measure(
    read: packages.Read, resolver: Resolver, known: dict[tuple, str], file_limits_max: int
) -> dict:
    archive = read.archive
    report = archive.report
    this_year = dt.datetime.now(dt.UTC).year
    people = archive.people

    events = sum(len(person.events) for person in people) + sum(
        len(family.events) for family in archive.families
    )
    citations = sum(
        len(person.citations)
        + sum(len(name.citations) for name in person.names)
        + sum(len(event.citations) for event in person.events)
        + sum(len(link.citations) for link in person.child_of)
        for person in people
    ) + sum(
        len(family.citations) + sum(len(event.citations) for event in family.events)
        for family in archive.families
    )
    media_links = (
        sum(
            len(person.media) + sum(len(event.media) for event in person.events)
            for person in people
        )
        + sum(len(family.media) for family in archive.families)
        + sum(len(source.media) for source in archive.sources)
    )

    present, missing, too_large = 0, [], 0
    for item in archive.media:
        member = read.package.find(item.path)
        if member is None:
            missing.append(item.path)
        elif member.file_size > file_limits_max:
            too_large += 1
            missing.append(item.path)
        else:
            present += 1

    place_refs = (
        [event.place for person in people for event in person.events if event.place is not None]
        + [
            event.place
            for family in archive.families
            for event in family.events
            if event.place is not None
        ]
        + [source.place for source in archive.sources if source.place is not None]
    )
    places = preview_places(resolver, place_refs)

    living = [person for person in people if mapping.living_guess(person, this_year)]
    conflicts = [person for person in people if mapping.single_conflicts(person)]

    in_file: dict[tuple, str] = {}
    duplicates: list[str] = []
    duplicate_count = 0
    for person in people:
        if not person.names:
            continue
        name = person.names[0]
        year = _birth_year(person)
        key = _duplicate_key(name.given, name.surname, year)
        if key is None:
            continue
        label = f"{mapping.display_name(person)} (b. {year})"
        if key in known:
            duplicate_count += 1
            if len(duplicates) < EXAMPLES:
                duplicates.append(f"{label} — already in the archive")
        elif key in in_file:
            duplicate_count += 1
            if len(duplicates) < EXAMPLES:
                duplicates.append(f"{label} — twice in the file")
        else:
            in_file[key] = label

    tags = Counter(report.tags)
    plans, _alias = plan_families(archive)
    header = archive.header
    decoded = read.decoded
    return {
        "file": {
            "gedcom_name": read.package.gedcom_name,
            "is_zip": read.package.is_zip,
            "gedcom_bytes": read.package.gedcom_bytes,
            "gedcom_version": header.gedcom_version or read.parsed.version,
            "program": header.program_name or header.program,
            "program_version": header.program_version,
            "encoding": decoded.encoding,
            "encoding_label": encoding.label(decoded.encoding),
            "declared_charset": decoded.declared,
            "encoding_reason": decoded.reason,
            "lines": read.parsed.lines,
        },
        "counts": {
            "people": len(people),
            "families": len(plans),
            "events": events,
            "sources": len(archive.sources),
            "repositories": len(archive.repositories),
            "citations": citations,
            "notes": _notes(read),
            "media_files": len(archive.media),
            "media_links": media_links,
            "places": places["distinct"],
        },
        "media": {
            "present": present,
            "missing": len(missing),
            "too_large": too_large,
            "missing_examples": missing[:EXAMPLES],
        },
        "places": places,
        "living": {
            "count": len(living),
            "examples": [mapping.display_name(person) for person in living[:EXAMPLES]],
        },
        "duplicates": {"count": duplicate_count, "examples": duplicates},
        "conflicts": {
            "count": len(conflicts),
            "examples": [
                f"{mapping.display_name(person)}: {', '.join(mapping.single_conflicts(person))}"
                for person in conflicts[:EXAMPLES]
            ],
        },
        "custom_tags": [{"tag": tag, "count": count} for tag, count in tags.most_common(TAG_LIST)],
        "custom_tag_total": sum(tags.values()),
        "patronymics_split": report.counts.get("patronymic_split", 0),
        "warnings": _warnings(report, read),
        "first_person": mapping.display_name(people[0]) if people else None,
        "total": Writer.total(archive),
    }


async def actor_names(db: AsyncSession, user_ids: set[UUID]) -> dict[UUID, str]:
    ids = {user_id for user_id in user_ids if user_id is not None}
    if not ids:
        return {}
    return {
        user_id: username
        for user_id, username in await db.execute(
            select(User.id, User.username).where(User.id.in_(ids))
        )
    }


def import_out(job: GedcomImport, who: dict[UUID, str]) -> dict:
    status = effective_status(job)
    result = dict(job.result or {})
    result.pop("media_refused", None)
    return {
        "id": job.id,
        "status": status,
        "file_name": job.file_name,
        "size_bytes": job.size_bytes,
        "encoding": job.encoding,
        "preview": job.preview or None,
        "result": result,
        "done": job.done,
        "total": job.total,
        "cancel_requested": job.cancel_requested,
        "error": (job.last_error or "The import stopped") if status == "failed" else None,
        "created_at": job.created_at,
        "created_by": who.get(job.created_by_id) if job.created_by_id else None,
        "finished_at": job.finished_at,
        "undone_at": job.undone_at,
        "undone_by": who.get(job.undone_by_id) if job.undone_by_id else None,
    }


__all__ = ["actor_names", "effective_status", "import_out", "is_active", "measure"]
