"""The workspace's name-form rules as rows and as the matcher's values, and the default
set a new workspace starts with (``default_rules.json``: data, like every rule)."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain import name_forms
from db.models import PatronymicRule, Person, PersonName, SurnameRule

DEFAULTS = Path(__file__).with_name("default_rules.json")


@cache
def _defaults() -> dict:
    return json.loads(DEFAULTS.read_text(encoding="utf-8"))


async def seed_workspace(db: AsyncSession, workspace_id: UUID) -> None:
    """Give a workspace without rules the default set (a workspace that has any keeps them)."""

    has_any = await db.scalar(
        select(PatronymicRule.id).where(PatronymicRule.workspace_id == workspace_id).limit(1)
    ) or await db.scalar(
        select(SurnameRule.id).where(SurnameRule.workspace_id == workspace_id).limit(1)
    )
    if has_any:
        return
    defaults = _defaults()
    for row in defaults["patronymics"]:
        db.add(
            PatronymicRule(
                workspace_id=workspace_id,
                kind=row["kind"],
                name=row["name"],
                name_key=name_forms.name_key(row["name"]),
                son=row["son"],
                daughter=row["daughter"],
            )
        )
    for row in defaults["surnames"]:
        db.add(
            SurnameRule(
                workspace_id=workspace_id,
                masculine=row["masculine"],
                masculine_key=name_forms.name_key(row["masculine"]),
                feminine=row["feminine"],
            )
        )
    await db.flush()


async def patronymic_rows(db: AsyncSession, workspace_id: UUID) -> list[PatronymicRule]:
    rows = (
        await db.scalars(select(PatronymicRule).where(PatronymicRule.workspace_id == workspace_id))
    ).all()
    # Exact names first, by name; then endings, longest first.
    return sorted(
        rows,
        key=lambda row: (
            row.kind != "exact",
            -len(row.name) if row.kind == "ending" else 0,
            row.name_key,
        ),
    )


async def surname_rows(db: AsyncSession, workspace_id: UUID) -> list[SurnameRule]:
    rows = (
        await db.scalars(select(SurnameRule).where(SurnameRule.workspace_id == workspace_id))
    ).all()
    return sorted(rows, key=lambda row: (-len(row.masculine), row.masculine_key))


def patronymic_rules(rows: list[PatronymicRule]) -> list[name_forms.PatronymicRule]:
    return [
        name_forms.PatronymicRule(row.kind, row.name, row.son, row.daughter)  # type: ignore[arg-type]
        for row in rows
    ]


def surname_rules(rows: list[SurnameRule]) -> list[name_forms.SurnameRule]:
    return [name_forms.SurnameRule(row.masculine, row.feminine) for row in rows]


async def known_men(db: AsyncSession, workspace_id: UUID) -> tuple[set[str], set[str]]:
    """The name keys of the workspace's men: their given names and their surnames. They
    settle a reverse form that the rules leave open (Петрович: Петро or Петр)."""

    rows = (
        await db.execute(
            select(PersonName.given, PersonName.surname)
            .join(
                Person,
                (Person.id == PersonName.person_id)
                & (Person.workspace_id == PersonName.workspace_id),
            )
            .where(PersonName.workspace_id == workspace_id, Person.sex == "male")
        )
    ).all()
    given = {name_forms.name_key(row.given) for row in rows if row.given}
    surnames = {name_forms.name_key(row.surname) for row in rows if row.surname}
    return given, surnames


def known_surname(summary: dict) -> str | None:
    """A person summary's birth surname, or None. The summary says "unknown" when nobody
    recorded it, which includes a woman known only by a married name: her husband's
    surname is never passed on as her birth family's."""

    birth = summary.get("birth_surname")
    return birth if birth and birth != "unknown" else None


def shown_surname(summary: dict) -> str | None:
    """The surname a person goes by now (a married one, if that is the shown name)."""

    return summary.get("surname") or known_surname(summary)


def lacks_surname(summary: dict) -> bool:
    return not summary.get("surname") and known_surname(summary) is None


def person_hints(
    patronymics: list[name_forms.PatronymicRule],
    surnames: list[name_forms.SurnameRule],
    person: dict,
    father: dict | None,
) -> dict:
    """The research list's "Add patronymic" / "Add surname" for a person without one whose
    birth father is known: the father's forms in the person's sex. Nothing is saved."""

    hints: dict = {"patronymic": None, "surname": None}
    sex = person.get("sex")
    if father is None or sex not in ("male", "female"):
        return hints
    if not person.get("patronymic"):
        found = name_forms.patronymic(patronymics, father.get("given"))
        if found:
            hints["patronymic"] = found.forms.male if sex == "male" else found.forms.female
    if lacks_surname(person):
        surname = known_surname(father)
        if surname:
            forms = name_forms.feminine(surnames, surname).forms
            hints["surname"] = forms.male if sex == "male" else forms.female
    return hints
