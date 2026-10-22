"""Reading name forms: the rules, what they make of a word (Settings → Try a name), the
add form's chips and the research suggestions. Nothing here writes a name."""

from __future__ import annotations

from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.archive import store, views
from app.application.name_forms import rules as stored
from app.contracts.name_forms import (
    FatherTryOut,
    HintSex,
    HintSource,
    NameFormsOut,
    NameHintOut,
    NameSuggestionsOut,
    NameTryOut,
    PatronymicRuleOut,
    PatronymicTryOut,
    SuggestionRelation,
    SurnameRuleOut,
    SurnameTryOut,
)
from app.domain import name_forms
from app.domain.graph import FamilyGraph

SEXES = (HintSex.MALE, HintSex.FEMALE)


async def list_rules(workspace: OperationContext, db: AsyncSession) -> NameFormsOut:
    workspace_id = workspace.workspace_id
    return NameFormsOut(
        patronymics=[
            PatronymicRuleOut.model_validate(row, from_attributes=True)
            for row in await stored.patronymic_rows(db, workspace_id)
        ],
        surnames=[
            SurnameRuleOut.model_validate(row, from_attributes=True)
            for row in await stored.surname_rows(db, workspace_id)
        ],
    )


async def try_name(text: str, workspace: OperationContext, db: AsyncSession) -> NameTryOut:
    workspace_id = workspace.workspace_id
    patronymic_rows = await stored.patronymic_rows(db, workspace_id)
    surname_rows = await stored.surname_rows(db, workspace_id)
    patronymics = stored.patronymic_rules(patronymic_rows)
    surnames = stored.surname_rules(surname_rows)
    known_given, known_surnames = await stored.known_men(db, workspace_id)

    found = name_forms.patronymic(patronymics, text)
    patronymic = None
    if found:
        row = patronymic_rows[patronymics.index(found.rule)]
        patronymic = PatronymicTryOut(
            son=found.forms.male, daughter=found.forms.female, rule_id=row.id
        )
    female = name_forms.feminine(surnames, text)
    surname = SurnameTryOut(
        masculine=female.forms.male,
        feminine=female.forms.female,
        rule_id=surname_rows[surnames.index(female.rule)].id if female.rule else None,
    )
    fathers = name_forms.father_candidates(patronymics, text)
    men = name_forms.masculine_candidates(surnames, text)
    return NameTryOut(
        patronymic=patronymic,
        surname=surname,
        masculine=FatherTryOut(
            given=name_forms.masculine(surnames, text, known_surnames), candidates=men
        ),
        father=FatherTryOut(
            given=name_forms.father_given(patronymics, text, known_given), candidates=fathers
        ),
    )


_surname_of = stored.known_surname


class _Context:
    """The rules and, read once when a reverse form needs them, the workspace's men."""

    def __init__(self, db: AsyncSession, workspace_id: UUID) -> None:
        self.db = db
        self.workspace_id = workspace_id
        self.patronymics: list[name_forms.PatronymicRule] = []
        self.surnames: list[name_forms.SurnameRule] = []
        self._men: tuple[set[str], set[str]] | None = None

    async def load(self) -> _Context:
        self.patronymics = stored.patronymic_rules(
            await stored.patronymic_rows(self.db, self.workspace_id)
        )
        self.surnames = stored.surname_rules(await stored.surname_rows(self.db, self.workspace_id))
        return self

    async def men(self) -> tuple[set[str], set[str]]:
        if self._men is None:
            self._men = await stored.known_men(self.db, self.workspace_id)
        return self._men


async def _from_father(
    rules: _Context, father: dict, hints: NameSuggestionsOut, source: HintSource
) -> None:
    """A child's patronymic and surname, both forms, from a known father."""

    found = name_forms.patronymic(rules.patronymics, father.get("given"))
    if found:
        hints.patronymic += [
            NameHintOut(value=found.forms.male, sex=HintSex.MALE, source=source),
            NameHintOut(value=found.forms.female, sex=HintSex.FEMALE, source=source),
        ]
    surname = _surname_of(father)
    if surname:
        forms = name_forms.feminine(rules.surnames, surname).forms
        hints.surname += [
            NameHintOut(value=forms.male, sex=HintSex.MALE, source=source),
            NameHintOut(value=forms.female, sex=HintSex.FEMALE, source=source),
        ]


async def _surname_both_ways(
    rules: _Context, person: dict, hints: NameSuggestionsOut, source: HintSource
) -> None:
    """Someone's surname in each sex's form (an ambiguous masculine form is left out)."""

    # A mother's is the one she goes by: a child of an unknown father takes it.
    surname = stored.shown_surname(person) if source is HintSource.MOTHER else _surname_of(person)
    if not surname or person.get("sex") not in ("male", "female"):
        return
    _given, known_surnames = await rules.men()
    for sex in SEXES:
        value = name_forms.surname_for(
            rules.surnames, surname, person["sex"], sex.value, known_surnames
        )
        if value:
            hints.surname.append(NameHintOut(value=value, sex=sex, source=source))


def _partners_of(graph: FamilyGraph, family_id: UUID) -> list[UUID]:
    family = graph.families[family_id]
    return [pid for pid in family.partners if pid is not None]


async def name_suggestions(
    person_id: UUID,
    relation: SuggestionRelation,
    family_id: UUID | None,
    other_parent_id: UUID | None,
    workspace: OperationContext,
    db: AsyncSession,
) -> NameSuggestionsOut:
    """The add form's chips for a new ``relation`` of ``person_id``: a child's from its
    father (else its surname from its mother), a father's from the child's patronymic and
    surname, a sibling's from the shared father or the person's own. A mother's or a
    partner's birth surname is never guessed."""

    workspace_id = workspace.workspace_id
    await store.get_person(db, workspace_id, person_id)
    hints = NameSuggestionsOut(given=[], patronymic=[], surname=[])
    if relation is SuggestionRelation.PARTNER:
        return hints
    graph = (await store.load_graph(db, workspace_id)).graph
    rules = await _Context(db, workspace_id).load()

    if relation is SuggestionRelation.CHILD:
        parents = [person_id]
        if family_id is not None:
            await store.check_families(db, workspace_id, [(family_id, "family_id")])
            parents += [pid for pid in _partners_of(graph, family_id) if pid != person_id]
        elif other_parent_id is not None:
            await store.check_people(db, workspace_id, [(other_parent_id, "other_parent_id")])
            parents.append(other_parent_id)
        people = await views.summaries(db, workspace_id, parents)
        fathers = [people[pid] for pid in parents if people[pid].get("sex") == "male"]
        mothers = [people[pid] for pid in parents if people[pid].get("sex") == "female"]
        if fathers:
            await _from_father(rules, fathers[0], hints, HintSource.FATHER)
        elif mothers:
            await _surname_both_ways(rules, mothers[0], hints, HintSource.MOTHER)
        return hints

    person = (await views.summaries(db, workspace_id, [person_id]))[person_id]
    if relation is SuggestionRelation.PARENT:
        # A father's: his given name from the child's patronymic, his surname the child's.
        known_given, known_surnames = await rules.men()
        given = name_forms.father_given(
            rules.patronymics, person.get("patronymic") or "", known_given
        )
        if given:
            hints.given.append(NameHintOut(value=given, sex=HintSex.MALE, source=HintSource.CHILD))
        surname = name_forms.surname_for(
            rules.surnames, _surname_of(person), person.get("sex") or "", "male", known_surnames
        )
        if surname:
            hints.surname.append(
                NameHintOut(value=surname, sex=HintSex.MALE, source=HintSource.CHILD)
            )
        return hints

    # A sibling joins the person's birth family: their father, recorded or not, is shared.
    family = graph.birth_family(person_id)
    father = None
    if family is not None:
        partners = await views.summaries(db, workspace_id, _partners_of(graph, family.id))
        father = next((p for p in partners.values() if p.get("sex") == "male"), None)
    if father is not None and father.get("given"):
        await _from_father(rules, father, hints, HintSource.FATHER)
        return hints
    known_given, _surnames = await rules.men()
    own = person.get("patronymic")
    if own:
        candidates = name_forms.father_candidates(rules.patronymics, own)
        forms = {
            (result.forms.male, result.forms.female)
            for name in candidates
            if (result := name_forms.patronymic(rules.patronymics, name))
        }
        if len(forms) > 1:
            given = name_forms.father_given(rules.patronymics, own, known_given)
            result = name_forms.patronymic(rules.patronymics, given) if given else None
            forms = {(result.forms.male, result.forms.female)} if result else set()
        if len(forms) == 1:
            male, female = next(iter(forms))
            hints.patronymic += [
                NameHintOut(value=male, sex=HintSex.MALE, source=HintSource.SIBLING),
                NameHintOut(value=female, sex=HintSex.FEMALE, source=HintSource.SIBLING),
            ]
    if father is not None and _surname_of(father):
        await _from_father(rules, {"surname": _surname_of(father)}, hints, HintSource.FATHER)
    else:
        await _surname_both_ways(rules, person, hints, HintSource.SIBLING)
    return hints
