"""The tree window, the home person and the dashboard."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store
from app.application.archive.suggestions import kinds, research_data
from app.application.archive.summaries import kept_snapshot, snapshot
from app.application.archive.views import FamilyDates
from app.application.people.queries import has_unsourced, missing_parents
from app.application.tree.cities import city
from app.contracts.tree import (
    DEFAULT_CARD_FIELDS,
    AvatarSize,
    CardField,
    CardStyle,
    DashboardOut,
    HomePersonIn,
    HomePersonOut,
    KinshipOut,
    RelationLanguage,
    TreeMode,
    TreeOut,
    TreePathOut,
    TreeScope,
    TreeSettingsOut,
    TreeSettingsPatch,
)
from app.domain.graph import WINDOW_CAP, FamilyGraph, shown_kind
from app.domain.kinship import Kinship, KinshipEngine, Namer, name_en
from app.domain.kinship_uk import name_uk
from app.domain.people import ENDING_TYPES
from app.ports.persistence import UnitOfWorkFactory
from db.models import Event, EventParticipant, HomePerson, Person, Source, TreeSettings

ON_THIS_DAY = 5
RECENT = 5
COVERAGE_GENERATIONS = 5


async def _home_person_id(db: AsyncSession, workspace: OperationContext) -> UUID | None:
    return await store.home_person_id(db, workspace.workspace_id, workspace.actor_id)


async def default_focus(
    db: AsyncSession, workspace: OperationContext, *, home: UUID | None = None
) -> UUID | None:
    """The Home person (``home`` when the caller has it already), else the person edited last."""

    if home is None:
        home = await _home_person_id(db, workspace)
    if home is not None:
        return home
    return (
        await db.execute(
            select(Person.id)
            .where(Person.workspace_id == workspace.workspace_id)
            .order_by(Person.updated_at.desc(), Person.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def tree(
    *,
    focus: UUID | None,
    up: int | None = None,
    down: int | None = None,
    mode: TreeScope | None = None,
    relation_language: RelationLanguage | None = None,
    workspace: OperationContext,
    db: AsyncSession,
) -> TreeOut:
    """``up`` / ``down`` / ``mode`` / ``relation_language`` left out follow the member's tree
    settings."""

    workspace_id = workspace.workspace_id
    window_up: int | None = up
    window_down: int | None = down
    settings = await tree_settings(db, workspace)
    if mode is None or up is None or down is None:
        mode = mode or TreeScope(settings.mode.value)
        window_up = settings.ancestors if up is None else up
        window_down = settings.descendants if down is None else down
    if mode is TreeScope.FAMILY:
        # The family card reaches one generation each way at most; the answer says so.
        window_up = 1 if up is None else min(up, 1)
        window_down = 1 if down is None else min(down, 1)
    home = await _home_person_id(db, workspace)
    if focus is None:
        focus = await default_focus(db, workspace, home=home)
    else:
        # An old link to a merged person focuses the survivor.
        focus = await store.person_read_as(db, workspace_id, focus)
        await store.get_person(db, workspace_id, focus)
    empty = {
        "focus_id": focus,
        "home_id": home,
        "up": window_up,
        "down": window_down,
        "mode": mode,
        "total": 0,
        "people": [],
        "families": [],
        "missing_parents": [],
        "more_up": [],
        "more_down": [],
    }
    if focus is None:
        return TreeOut.model_validate(empty)
    # A whole archive's snapshot already kept (People or the Dashboard read it since the last
    # change) has the window's summaries and their research worked out; else the window's own.
    kept = kept_snapshot(workspace_id)
    rows = kept.rows if kept is not None else await store.load_graph(db, workspace_id)
    graph = rows.graph
    window = graph.window(focus, window_up, window_down, mode.value, cap=WINDOW_CAP)
    kinship: dict[UUID, Kinship | None] = {}
    if home is not None:
        engine = await kinship_engine(db, workspace_id, rows)
        language = relation_language or settings.relation_language
        kinship = engine.relations(home, window.generation, NAMERS[language])
    if kept is not None:
        snap = kept
        research = await research_data(db, snap)
    else:
        snap = await snapshot(db, workspace_id, window.generation, rows=rows)
        research = await research_data(db, snap, set(window.generation))
    dates = FamilyDates(
        await store.load_participations(
            db, workspace_id, person_ids=(), family_ids=set(window.families), principal_only=True
        ),
        snap.places,
    )
    in_window = window.generation
    missing = []
    for person_id in in_window:
        family, lacking = graph.missing_parents(person_id)
        if lacking:
            missing.append(
                {
                    "person_id": person_id,
                    "family_id": family.id if family else None,
                    "missing": lacking,
                    "direct": person_id in window.direct,
                }
            )
    return TreeOut.model_validate(
        {
            **empty,
            "up": window.up,
            "down": window.down,
            "total": window.total,
            "people": [
                {
                    **snap.summary(person_id),
                    "generation": level,
                    "city": city(snap, person_id),
                    "kinship": _kinship_out(kinship.get(person_id)),
                    "photo": snap.photo_gap(person_id, research.photos),
                    "suggestions": kinds(snap, research, person_id),
                }
                for person_id, level in in_window.items()
            ],
            "families": [
                {
                    "id": family_id,
                    "partner1_id": graph.families[family_id].partner1_id,
                    "partner2_id": graph.families[family_id].partner2_id,
                    "kind": dates.kind(family_id, rows.families[family_id].kind),
                    "children": [
                        {
                            "person_id": link.child_id,
                            "relation1": link.relation1,
                            "relation2": link.relation2,
                            "position": link.position,
                        }
                        for link in graph.families[family_id].children
                        if link.child_id in in_window
                    ],
                    "marriage": dates.display(family_id, "marriage"),
                    "divorce": dates.display(family_id, "divorce"),
                    "ended": dates.ended(family_id),
                }
                for family_id in window.families
            ],
            "missing_parents": missing,
            "more_up": [
                {"person_id": pid, "hidden": count} for pid, count in window.more_up.items()
            ],
            "more_down": [
                {"person_id": pid, "hidden": count} for pid, count in window.more_down.items()
            ],
        }
    )


# -- kinship ---------------------------------------------------------------------

# The member's `relation_language` → the words the relation names are built in.
NAMERS: dict[RelationLanguage, Namer] = {RelationLanguage.EN: name_en, RelationLanguage.UK: name_uk}


async def kinship_engine(
    db: AsyncSession, workspace_id: UUID, rows: store.GraphRows, graph: FamilyGraph | None = None
) -> KinshipEngine:
    """The archive's kinship, over ``graph`` when given (the archive's graph with a change)."""

    rows_sex = await db.execute(
        select(Person.id, Person.sex).where(Person.workspace_id == workspace_id)
    )
    sex = {person_id: value for person_id, value in rows_sex}
    family_events = (
        await db.execute(
            select(EventParticipant.family_id, Event.type)
            .join(
                Event,
                (Event.id == EventParticipant.event_id)
                & (Event.workspace_id == EventParticipant.workspace_id),
            )
            .where(
                EventParticipant.workspace_id == workspace_id,
                EventParticipant.family_id.is_not(None),
                EventParticipant.role == "principal",
                Event.type.in_((*ENDING_TYPES, "marriage")),
            )
        )
    ).all()
    ended = {family_id for family_id, kind in family_events if kind in ENDING_TYPES}
    married = {family_id for family_id, kind in family_events if kind == "marriage"}
    kinds = {
        family_id: shown_kind(family.kind, family_id in married)
        for family_id, family in rows.families.items()
    }
    return KinshipEngine(graph or rows.graph, sex, kinds, ended)


def _kinship_out(kinship: Kinship | None) -> KinshipOut | None:
    if kinship is None:
        return None
    coefficient = kinship.coefficient
    return KinshipOut(
        name=kinship.name,
        coefficient=f"{coefficient.numerator}/{coefficient.denominator}" if coefficient else None,
        blood=kinship.blood,
    )


async def path(
    *,
    start: UUID,
    end: UUID,
    relation_language: RelationLanguage | None = None,
    workspace: OperationContext,
    db: AsyncSession,
) -> TreePathOut:
    """How ``end`` is related to ``start`` and the chain that name describes, named in
    ``relation_language`` (the member's tree setting when left out)."""

    workspace_id = workspace.workspace_id
    await store.check_people(db, workspace_id, [(start, "from"), (end, "to")])
    rows = await store.load_graph(db, workspace_id)
    engine = await kinship_engine(db, workspace_id, rows)
    language = relation_language or (await tree_settings(db, workspace)).relation_language
    found = engine.path(start, end, NAMERS[language])
    return TreePathOut.model_validate(
        {
            "kinship": _kinship_out(found.kinship),
            "people": found.people,
            "links": [
                {
                    "from_id": link.from_id,
                    "to_id": link.to_id,
                    "kind": link.kind,
                    "family_id": link.family_id,
                }
                for link in found.links
            ],
            "turn_partners": found.turn_partners,
        }
    )


# -- tree settings ---------------------------------------------------------------


async def tree_settings(db: AsyncSession, workspace: OperationContext) -> TreeSettingsOut:
    row = await db.get(TreeSettings, (workspace.workspace_id, workspace.actor_id))
    if row is None:
        return TreeSettingsOut(
            mode=TreeMode.DIRECT,
            newer_on_top=True,
            family_sides=True,
            ancestors=None,
            descendants=None,
            card_fields=list(DEFAULT_CARD_FIELDS),
            avatar_size=AvatarSize.SMALL,
            card_style=CardStyle.SIDE,
            minimap=True,
            generation_labels=True,
            relation_language=RelationLanguage.EN,
        )
    return _settings_out(row)


def _settings_out(row: TreeSettings) -> TreeSettingsOut:
    return TreeSettingsOut(
        mode=TreeMode(row.mode),
        newer_on_top=row.newer_on_top,
        family_sides=row.family_sides,
        ancestors=row.ancestors,
        descendants=row.descendants,
        card_fields=[CardField(value) for value in row.card_fields],
        avatar_size=AvatarSize(row.avatar_size),
        card_style=CardStyle(row.card_style),
        minimap=row.minimap,
        generation_labels=row.generation_labels,
        relation_language=RelationLanguage(row.relation_language),
    )


async def get_tree_settings(workspace: OperationContext, db: AsyncSession) -> TreeSettingsOut:
    return await tree_settings(db, workspace)


async def update_tree_settings(
    payload: TreeSettingsPatch,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> TreeSettingsOut:
    async with uow_factory() as uow:
        key = (workspace.workspace_id, workspace.actor_id)
        row = await db.get(TreeSettings, key)
        if row is None:
            row = TreeSettings(
                workspace_id=key[0],
                user_id=key[1],
                mode=TreeMode.DIRECT.value,
                newer_on_top=True,
                family_sides=True,
                card_fields=[field.value for field in DEFAULT_CARD_FIELDS],
                avatar_size=AvatarSize.SMALL.value,
                card_style=CardStyle.SIDE.value,
                minimap=True,
                generation_labels=True,
                relation_language=RelationLanguage.EN.value,
            )
            db.add(row)
        if payload.mode is not None:
            row.mode = payload.mode.value
        if payload.newer_on_top is not None:
            row.newer_on_top = payload.newer_on_top
        if payload.family_sides is not None:
            row.family_sides = payload.family_sides
        # Null is a value here (all generations): a limit changes only when it is sent.
        if "ancestors" in payload.model_fields_set:
            row.ancestors = payload.ancestors
        if "descendants" in payload.model_fields_set:
            row.descendants = payload.descendants
        if payload.card_fields is not None:
            row.card_fields = [field.value for field in payload.card_fields]
        if payload.avatar_size is not None:
            row.avatar_size = payload.avatar_size.value
        if payload.card_style is not None:
            row.card_style = payload.card_style.value
        if payload.minimap is not None:
            row.minimap = payload.minimap
        if payload.generation_labels is not None:
            row.generation_labels = payload.generation_labels
        if payload.relation_language is not None:
            row.relation_language = payload.relation_language.value
        await db.flush()
        result = _settings_out(row)
        await uow.commit()
        return result


# -- home person -----------------------------------------------------------------


async def get_home_person(workspace: OperationContext, db: AsyncSession) -> HomePersonOut:
    person_id = await _home_person_id(db, workspace)
    if person_id is None:
        return HomePersonOut(person=None)
    snap = await snapshot(db, workspace.workspace_id, {person_id})
    return HomePersonOut.model_validate({"person": snap.summary(person_id)})


async def set_home_person(
    payload: HomePersonIn,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> HomePersonOut:
    workspace_id = workspace.workspace_id
    async with uow_factory() as uow:
        await store.check_people(db, workspace_id, [(payload.person_id, "person_id")])
        row = await db.get(HomePerson, (workspace_id, workspace.actor_id))
        if row is None:
            db.add(
                HomePerson(
                    workspace_id=workspace_id,
                    user_id=workspace.actor_id,
                    person_id=payload.person_id,
                )
            )
        else:
            row.person_id = payload.person_id
        await db.flush()
        snap = await snapshot(db, workspace_id, {payload.person_id})
        result = HomePersonOut.model_validate({"person": snap.summary(payload.person_id)})
        await uow.commit()
        return result


async def clear_home_person(
    workspace: OperationContext, db: AsyncSession, uow_factory: UnitOfWorkFactory
) -> HomePersonOut:
    async with uow_factory() as uow:
        await db.execute(
            delete(HomePerson).where(
                HomePerson.workspace_id == workspace.workspace_id,
                HomePerson.user_id == workspace.actor_id,
            ),
            execution_options={"synchronize_session": False},
        )
        await uow.commit()
        return HomePersonOut(person=None)


# -- dashboard -------------------------------------------------------------------


def _years(then: date, today: date) -> int:
    return today.year - then.year


def coverage(graph: FamilyGraph, home: UUID) -> list[dict]:
    """Known birth ancestors of ``home`` per generation, out of 2^n."""

    found = []
    level = {home}
    for generation in range(1, COVERAGE_GENERATIONS + 1):
        level = {parent for person in level for parent in graph.birth_parents(person)}
        found.append({"generation": generation, "known": len(level), "of": 2**generation})
    return found


async def dashboard(workspace: OperationContext, db: AsyncSession) -> DashboardOut:
    workspace_id = workspace.workspace_id
    snap = await snapshot(db, workspace_id)
    graph = snap.graph
    summaries = {person_id: snap.summary(person_id) for person_id in snap.people}
    sources = (
        await db.execute(
            select(func.count()).select_from(Source).where(Source.workspace_id == workspace_id)
        )
    ).scalar_one()
    event_ids = set(
        (await db.execute(select(Event.id).where(Event.workspace_id == workspace_id))).scalars()
    )
    unsourced_events = len(event_ids - snap.cited.events)
    unsourced_names = sum(
        1 for names in snap.names.values() for name in names if name.id not in snap.cited.names
    )
    research = await research_data(db, snap)
    photos = research.photos
    found = {pid: set(kinds(snap, research, pid)) for pid in snap.people}

    def having(*wanted: str) -> int:
        return sum(1 for found_kinds in found.values() if found_kinds.intersection(wanted))

    birth_years = [
        birth.start.year
        for birth in (snap.birth_date(person_id) for person_id in snap.people)
        if birth is not None and birth.start is not None
    ]

    home_id = await _home_person_id(db, workspace)
    home = None
    if home_id is not None and home_id in summaries:
        home = {
            "person": summaries[home_id],
            "parents": len(graph.parent_ids(home_id)),
            "partners": len(graph.partner_ids(home_id)),
            "children": len(graph.children_ids(home_id)),
        }

    today = snap.today
    on_this_day: dict[UUID, dict] = {}
    for item in snap.principals:
        event = item.event
        if event.type not in ("birth", "marriage") or event.date_qualifier != "exact":
            continue
        day = event.date_earliest
        if (
            day is None
            or day != event.date_latest
            or (day.month, day.day) != (today.month, today.day)
        ):
            continue
        years = _years(day, today)
        if years <= 0:
            continue
        entry = on_this_day.setdefault(
            event.id,
            {
                "event_id": event.id,
                "date": store.event_date(event).display,  # type: ignore[union-attr]
                "place": snap.places.of(event),
                "place_text": event.place_text,
                "years": years,
                "people": [],
                "kind": "anniversary",
            },
        )
        if item.participant.family_id is not None:
            if event.type != "marriage":
                continue
            family = graph.families.get(item.participant.family_id)
            entry["people"] += [summaries[pid] for pid in family.partners] if family else []
        elif event.type == "birth" and item.participant.person_id in summaries:
            summary = summaries[item.participant.person_id]
            entry["people"].append(summary)
            entry["kind"] = "birthday" if summary["living"] else "birth"
    days = [entry for entry in on_this_day.values() if entry["people"]]
    days.sort(key=lambda entry: (-entry["years"], str(entry["event_id"])))

    recent = sorted(summaries.values(), key=lambda s: (s["updated_at"], str(s["id"])), reverse=True)
    return DashboardOut.model_validate(
        {
            "today": today,
            "totals": {
                "people": len(snap.people),
                "families": len(graph.families),
                "events": len(event_ids),
                "sources": sources,
                "living": sum(1 for summary in summaries.values() if summary["living"]),
                "generations": graph.generations(),
                "first_birth_year": min(birth_years, default=None),
                "last_birth_year": max(birth_years, default=None),
            },
            "home": home,
            "on_this_day": days[:ON_THIS_DAY],
            "recent": [
                {"person": summary, "updated_at": summary["updated_at"]}
                for summary in recent[:RECENT]
            ],
            "research": {
                "without_parents": sum(1 for pid in snap.people if not graph.parent_ids(pid)),
                "missing_parents": sum(1 for pid in snap.people if missing_parents(snap, pid)),
                "without_birth_date": sum(
                    1
                    for pid in snap.people
                    if (birth := snap.birth_date(pid)) is None or birth.start is None
                ),
                "with_conflicts": sum(1 for summary in summaries.values() if summary["conflict"]),
                "unsourced_facts": unsourced_events + unsourced_names,
                "unsourced_events": unsourced_events,
                "unsourced_names": unsourced_names,
                "unsourced_people": sum(
                    1 for summary in summaries.values() if has_unsourced(summary)
                ),
                "without_sources": sum(
                    1 for summary in summaries.values() if not summary["sourced"]
                ),
                "photo": sum(1 for pid in snap.people if snap.photo_gap(pid, photos) is not None),
                "possible_duplicates": having("duplicate"),
                "without_death": having("death"),
                "sex_unknown": having("sex"),
                "names_to_add": having("patronymic", "surname"),
            },
            "coverage": coverage(graph, home_id) if home is not None else [],
        }
    )
