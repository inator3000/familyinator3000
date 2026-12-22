"""Research suggestions (``SUGGESTION_RULE``): one rule over a snapshot, for one person's
list (the person page, the tree's panel) and for many people at once (the tree card's
count, the legend's chips, the Dashboard's to-do). The words and the actions are the
client's; a suggestion here says what it is about. A group the archive turned off
(``SUGGESTION_GROUPS``, Settings → Research suggestions) is left out here, so it leaves
every one of them at once."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import duplicates as duplicate_reads
from app.application.archive import store
from app.application.archive.summaries import Snapshot, birth_surname
from app.application.media import reads as media_reads
from app.application.name_forms import rules as name_rules
from app.domain import name_forms
from app.domain.dates import GenealogicalDate
from db.models import Event, Person, PersonName, SuggestionDismissal, SuggestionGroupOff

# The facts a source is asked for one by one; the person's other events are one suggestion.
VITALS = ("birth", "marriage", "death")

# Settings' switches (``SuggestionGroup``): the suggestion kinds each one makes.
SUGGESTION_GROUPS: dict[str, tuple[str, ...]] = {
    "parents": ("parents",),
    "birth": ("birth",),
    "death": ("death",),
    "sources": ("source", "events_source", "names_source"),
    "conflicts": ("conflict",),
    "duplicates": ("duplicate",),
    "photo": ("photo",),
    "names": ("patronymic", "surname"),
    "sex": ("sex",),
}

# The Dashboard's research counters (``ResearchOut``) by the group whose suggestions they
# count; a group turned off counts 0, so its to-do row goes too.
COUNTER_GROUPS: dict[str, str] = {
    "without_parents": "parents",
    "missing_parents": "parents",
    "without_birth_date": "birth",
    "with_conflicts": "conflicts",
    "unsourced_facts": "sources",
    "unsourced_events": "sources",
    "unsourced_names": "sources",
    "unsourced_people": "sources",
    "without_sources": "sources",
    "photo": "photo",
    "possible_duplicates": "duplicates",
    "without_death": "death",
    "sex_unknown": "sex",
    "names_to_add": "names",
}


# The people behind each to-do row that opens as a list: whoever has one of these
# suggestions. The Dashboard's counters and the list use this one rule.
RESEARCH_LISTS: dict[str, frozenset[str]] = {
    group: frozenset(SUGGESTION_GROUPS[group])
    for group in ("duplicates", "birth", "death", "photo", "names", "sex")
}


async def groups_off(db: AsyncSession, workspace_id: UUID) -> list[str]:
    """The groups the archive turned off, in the switches' order."""

    rows = set(
        (
            await db.execute(
                select(SuggestionGroupOff.suggestion_group).where(
                    SuggestionGroupOff.workspace_id == workspace_id
                )
            )
        ).scalars()
    )
    return [group for group in SUGGESTION_GROUPS if group in rows]


@dataclass
class ResearchData:
    """What the rule reads beyond the snapshot, for its people: the name forms, possible
    duplicates, photo dates, the "Not needed" answers and their birth fathers' names."""

    patronymics: list[name_forms.PatronymicRule]
    surnames: list[name_forms.SurnameRule]
    duplicates: dict[UUID, list[dict]]
    photos: dict[UUID, list[GenealogicalDate | None]]
    dismissed: set[tuple[UUID, str]]
    # The groups the archive turned off (``groups_off``).
    off: list[str] = field(default_factory=list)
    # A birth parent's sex and names as a summary gives them (``father_fields``).
    parents: dict[UUID, dict] = field(default_factory=dict)
    _lists: dict[UUID, list[dict]] = field(default_factory=dict)


async def research_data(
    db: AsyncSession, snap: Snapshot, person_ids: set[UUID] | None = None
) -> ResearchData:
    """For ``person_ids`` (everyone in the snapshot when None). Everyone's is kept with the
    snapshot: a whole archive's snapshot is kept until the archive changes, and every
    write the rule reads (a dismissal, a name form, a photo) changes it."""

    if person_ids is None and snap.research is not None:
        return snap.research
    workspace_id = snap.workspace_id
    assert workspace_id is not None
    dismissals = select(SuggestionDismissal.person_id, SuggestionDismissal.kind).where(
        SuggestionDismissal.workspace_id == workspace_id
    )
    if person_ids is not None:
        dismissals = dismissals.where(SuggestionDismissal.person_id.in_(person_ids))
    scope = set(snap.people) if person_ids is None else person_ids
    parent_ids = {
        parent.person_id
        for pid in scope
        for parent in snap.graph.parents(pid)
        if parent.relation == "birth"
    }
    parents = {
        pid: father_fields(snap.names.get(pid, []), snap.people[pid].sex)
        for pid in parent_ids
        if pid in snap.people
    }
    if outside := parent_ids - set(parents):
        names = await store.load_names(db, workspace_id, outside)
        for pid, sex in await db.execute(
            select(Person.id, Person.sex).where(
                Person.workspace_id == workspace_id, Person.id.in_(outside)
            )
        ):
            parents[pid] = father_fields(names.get(pid, []), sex)
    # A group turned off is not worked out at all (pairing namesakes is the dearest part).
    off = await groups_off(db, workspace_id)
    data = ResearchData(
        patronymics=name_rules.patronymic_rules(await name_rules.patronymic_rows(db, workspace_id)),
        surnames=name_rules.surname_rules(await name_rules.surname_rows(db, workspace_id)),
        duplicates={}
        if "duplicates" in off
        else await duplicate_reads.possible_duplicates_of(db, workspace_id, person_ids, snap.graph),
        photos={}
        if "photo" in off
        else await media_reads.photo_dates(db, workspace_id, person_ids),
        dismissed={(pid, kind) for pid, kind in await db.execute(dismissals)},
        parents=parents,
        off=off,
    )
    if person_ids is None:
        snap.research = data
    return data


def father_fields(names: list[PersonName], sex: str) -> dict:
    """What the name forms read of a father, as his summary has it: the primary name's parts,
    the birth surname and the sex."""

    primary = names[0] if names else None
    return {
        "given": primary.given if primary else None,
        "patronymic": primary.patronymic if primary else None,
        "surname": primary.surname if primary else None,
        "birth_surname": birth_surname(names),
        "sex": sex,
    }


def birth_father(snap: Snapshot, data: ResearchData, person_id: UUID) -> dict | None:
    """The person's first male birth parent."""

    for parent in snap.graph.parents(person_id):
        found = data.parents.get(parent.person_id) if parent.relation == "birth" else None
        if found is not None and found["sex"] == "male":
            return found
    return None


def name_hints(snap: Snapshot, data: ResearchData, person_id: UUID) -> dict:
    """A missing patronymic or surname in the birth father's form."""

    summary = snap.summary(person_id)
    father = birth_father(snap, data, person_id)
    lacks = not summary["patronymic"] or name_rules.lacks_surname(summary)
    if father is None or not lacks:
        return {"patronymic": None, "surname": None}
    return name_rules.person_hints(data.patronymics, data.surnames, summary, father)


def sex_hint(data: ResearchData, summary: dict) -> dict | None:
    """What the patronymic says of a person whose sex is unknown. Nothing is set by it."""

    patronymic = summary["patronymic"]
    if summary["sex"] != "unknown" or not patronymic:
        return None
    sex = name_forms.sex_from_patronymic(data.patronymics, patronymic)
    return {"sex": sex, "patronymic": patronymic} if sex else None


def _unsourced_vitals(snap: Snapshot, person_id: UUID) -> list[tuple[Event, bool]]:
    """The preferred birth, each family's preferred marriage and the death without a
    citation, each with whether it is the person's own (not a family's). A conflicting one
    is left out: choosing the preferred record comes first."""

    cited = snap.cited.events
    conflicting = snap.conflicting_event_ids(person_id)
    own_ids = set()
    found: list[tuple[Event, bool]] = []
    for fact in snap.facts.get(person_id, []):
        event: Event = fact.ref  # type: ignore[assignment]
        own_ids.add(event.id)
        if (
            fact.preferred
            and event.type in ("birth", "death")
            and event.id not in cited
            and event.id not in conflicting
        ):
            found.append((event, True))
    for item in (
        part
        for family in snap.graph.partner_families(person_id)
        for part in snap.family_parts.get(family.id, [])
    ):
        event = item.event
        if (
            item.participant.preferred
            and event.type == "marriage"
            and event.id not in own_ids
            and event.id not in cited
        ):
            own_ids.add(event.id)
            found.append((event, False))
    found.sort(key=lambda pair: store.life_order(pair[0], own=pair[1]))
    found.sort(key=lambda pair: VITALS.index(pair[0].type))
    return found


def suggestions(snap: Snapshot, data: ResearchData, person_id: UUID) -> list[dict]:
    """The person's suggestions in order (``SuggestionOut``); kept with ``data``."""

    if person_id in data._lists:
        return data._lists[person_id]
    summary = snap.summary(person_id)
    dismissed = {kind for pid, kind in data.dismissed if pid == person_id}
    items: list[dict] = [
        {"key": f"conflict-{event_type}", "kind": "conflict", "event_type": event_type}
        for event_type in summary["conflicts"]
    ]
    items += [
        {"key": f"duplicate-{other['id']}", "kind": "duplicate", "duplicate": other}
        for other in data.duplicates.get(person_id, [])
    ]
    vitals = _unsourced_vitals(snap, person_id)
    items += [
        {
            "key": f"source-{event.id}",
            "kind": "source",
            "event_id": event.id,
            "event_type": event.type,
        }
        for event, _own in vitals
    ]
    others = summary["unsourced_events"] - len(vitals)
    if others > 0:
        items.append({"key": "events-source", "kind": "events_source", "count": others})
    if summary["unsourced_names"] > 0:
        items.append(
            {"key": "names-source", "kind": "names_source", "count": summary["unsourced_names"]}
        )
    birth = snap.birth_date(person_id)
    if birth is None or birth.start is None:
        recorded = summary["birth"]
        items.append(
            {
                "key": "birth",
                "kind": "birth",
                "event_id": recorded["event_id"] if recorded else None,
            }
        )
    if not summary["living"] and summary["death"] is None:
        items.append({"key": "death", "kind": "death"})
    # A parent is missing: then a father or a mother is offered (``Snapshot.missing_parents``).
    if snap.graph.missing_parents(person_id)[1] > 0:
        items.append({"key": "parents", "kind": "parents"})
    photo = photo_gap(snap, data, person_id)
    if photo is not None:
        items.append({"key": "photo", "kind": "photo", "photo": photo})
    if summary["sex"] == "unknown" and "sex" not in dismissed:
        items.append(
            {"key": "sex", "kind": "sex", "sex_hint": sex_hint(data, summary), "dismissable": True}
        )
    hints = name_hints(snap, data, person_id)
    if hints["patronymic"] and "patronymic" not in dismissed:
        items.append(
            {
                "key": "patronymic",
                "kind": "patronymic",
                "name": hints["patronymic"],
                "dismissable": True,
            }
        )
    if (hints["surname"] or not summary["surname"]) and "surname" not in dismissed:
        items.append(
            {"key": "surname", "kind": "surname", "name": hints["surname"], "dismissable": True}
        )
    off = {kind for group in data.off for kind in SUGGESTION_GROUPS[group]}
    items = [item for item in items if item["kind"] not in off]
    data._lists[person_id] = items
    return items


def photo_gap(snap: Snapshot, data: ResearchData, person_id: UUID) -> str | None:
    """The person's Photo gap; none while the archive has photo suggestions off."""

    return None if "photo" in data.off else snap.photo_gap(person_id, data.photos)


def counters(data: ResearchData, research: dict[str, int]) -> dict[str, int]:
    """The Dashboard's research counters with the groups turned off at 0."""

    return {key: 0 if COUNTER_GROUPS[key] in data.off else value for key, value in research.items()}


def kinds(snap: Snapshot, data: ResearchData, person_id: UUID) -> list[str]:
    """The kinds of the person's suggestions, one per suggestion (the tree card's count)."""

    return [item["kind"] for item in suggestions(snap, data, person_id)]


def on_list(snap: Snapshot, data: ResearchData, person_id: UUID, research: str) -> bool:
    """Whether the person is on this to-do list (``RESEARCH_LISTS``)."""

    return not RESEARCH_LISTS[research].isdisjoint(kinds(snap, data, person_id))
