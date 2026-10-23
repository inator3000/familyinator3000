"""The name-form matcher on the default Ukrainian rules (``default_rules.json``) and on
rules a member adds: exact over ending, the longest ending, case, both sexes' forms, the
way back and its ranking."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.domain import name_forms
from app.domain.name_forms import PatronymicRule, SurnameRule

DEFAULTS = json.loads(
    (
        Path(__file__).resolve().parents[1] / "app/application/name_forms/default_rules.json"
    ).read_text(encoding="utf-8")
)
PATRONYMICS = [PatronymicRule(**row) for row in DEFAULTS["patronymics"]]
SURNAMES = [SurnameRule(**row) for row in DEFAULTS["surnames"]]


def forms(father: str) -> tuple[str, str] | None:
    found = name_forms.patronymic(PATRONYMICS, father)
    return (found.forms.male, found.forms.female) if found else None


@pytest.mark.parametrize(
    ("father", "son", "daughter"),
    [
        ("Олександр", "Олександрович", "Олександрівна"),
        ("Тарас", "Тарасович", "Тарасівна"),
        ("Петро", "Петрович", "Петрівна"),
        ("Микита", "Микитович", "Микитівна"),
        ("Андрій", "Андрійович", "Андріївна"),
        ("Василь", "Васильович", "Василівна"),
    ],
)
def test_the_endings_give_both_forms(father, son, daughter):
    assert forms(father) == (son, daughter)


@pytest.mark.parametrize(
    "rule", [rule for rule in PATRONYMICS if rule.kind == "exact"], ids=lambda rule: rule.name
)
def test_every_seeded_exception_beats_the_endings(rule):
    assert forms(rule.name) == (rule.son, rule.daughter)
    # And the way back finds the father.
    assert name_forms.father_given(PATRONYMICS, rule.son, set()) == rule.name


def test_an_exact_name_beats_an_ending_and_a_longer_ending_a_shorter():
    rules = [
        PatronymicRule("ending", "", "ович-0", "івна-0"),
        PatronymicRule("ending", "о", "ович-1", "івна-1"),
        PatronymicRule("ending", "ло", "лович-2", "лівна-2"),
        PatronymicRule("exact", "Павло", "Павлович-e", "Павлівна-e"),
    ]

    def son(name):
        return name_forms.patronymic(rules, name).forms.male

    assert son("Павло") == "Павлович-e"
    assert son("Михайло") == "Михайлович-2"
    assert son("Петро") == "Петрович-1"
    assert son("Тарас") == "Тарасович-0"


def test_matching_ignores_case_and_composition_and_keeps_the_inputs_capitals():
    assert forms("микола") == ("миколайович", "миколаївна")
    assert forms("МИКОЛА") == ("МИКОЛАЙОВИЧ", "МИКОЛАЇВНА")
    # "й" written as и + a combining breve is the same letter.
    assert forms("Андрі" + "и\u0306") == ("Андрійович", "Андріївна")
    assert forms("  Тарас ") == ("Тарасович", "Тарасівна")


def test_an_ending_rule_keeps_to_its_script():
    # The Cyrillic default ending never turns a Latin name into "Mykolaович".
    assert name_forms.patronymic(PATRONYMICS, "Mykola") is None
    assert name_forms.feminine(SURNAMES, "Kovalskyi").forms.female == "Kovalskyi"
    # A Latin rule an archive can save beside the defaults works on Latin names only.
    latin = [PatronymicRule("ending", "o", "ovych", "ivna")]
    assert name_forms.patronymic(latin + PATRONYMICS, "Petro").forms.male == "Petrovych"
    assert name_forms.patronymic(latin + PATRONYMICS, "Петро").forms.male == "Петрович"


def test_a_name_is_never_all_ending():
    rules = [
        PatronymicRule("ending", "", "ович", "івна"),
        PatronymicRule("ending", "ян", "янчич", "янчівна"),
    ]
    assert name_forms.patronymic(rules, "Степан").forms.male == "Степан" + "ович"
    assert name_forms.patronymic(rules, "Богдян").forms.male == "Богдянчич"
    # "Ян" is the ending itself: the default rule names him.
    assert name_forms.patronymic(rules, "Ян").forms.male == "Янович"


def test_the_way_back_drops_a_surname_a_longer_rule_would_turn_otherwise():
    rules = [SurnameRule("ий", "а"), SurnameRule("ний", "ня")]
    # Крайний's feminine is Крайня (the longer rule), so Крайна is not his: it stays as it is.
    assert name_forms.masculine_candidates(rules, "Крайна") == ["Крайна"]
    assert name_forms.masculine(rules, "Крайна", set()) == "Крайна"
    assert name_forms.masculine(rules, "Крайня", set()) == "Крайний"


def test_no_father_no_patronymic():
    assert name_forms.patronymic(PATRONYMICS, "") is None
    assert name_forms.patronymic(PATRONYMICS, None) is None
    assert name_forms.patronymic([], "Тарас") is None


@pytest.mark.parametrize(
    ("masculine", "feminine", "alone"),
    [
        ("Ковальський", "Ковальська", True),
        ("Кульчицький", "Кульчицька", True),
        ("Ярузький", "Ярузька", True),
        ("Іванов", "Іванова", True),
        ("Медведев", "Медведева", True),
        ("Ігнатьєв", "Ігнатьєва", True),
        ("Пушкин", "Пушкина", True),
        ("Кузьмін", "Кузьміна", True),
        ("Ільїн", "Ільїна", True),
        # A one-letter ending (а, я) also fits a surname the same for both sexes: the way
        # back needs the workspace to know one of the two.
        ("Білий", "Біла", False),
    ],
)
def test_a_surname_in_both_sexes_forms_and_back(masculine, feminine, alone):
    assert name_forms.feminine(SURNAMES, masculine).forms.female == feminine
    assert name_forms.masculine(SURNAMES, feminine, set()) == (masculine if alone else None)
    known = {name_forms.name_key(masculine)}
    assert name_forms.masculine(SURNAMES, feminine, known) == masculine


@pytest.mark.parametrize("surname", ["Гаврилюк", "Шевченко", "Ковалів", "Гордієнко"])
def test_a_surname_no_rule_matches_keeps_its_form(surname):
    result = name_forms.feminine(SURNAMES, surname)
    assert (result.forms.male, result.forms.female, result.rule) == (surname, surname, None)
    assert name_forms.masculine(SURNAMES, surname, set()) == surname


def test_the_way_back_ranks_the_workspaces_names_and_stays_silent_when_ambiguous():
    # Петрович: Петро (ending о) or Петр (the empty ending) — and Петра, by the ending а.
    assert set(name_forms.father_candidates(PATRONYMICS, "Петрович")) == {"Петро", "Петр", "Петра"}
    assert name_forms.father_given(PATRONYMICS, "Петрович", set()) is None
    assert name_forms.father_given(PATRONYMICS, "Петрович", {"петро", "іван"}) == "Петро"
    assert name_forms.father_given(PATRONYMICS, "Петрович", {"петро", "петр"}) is None
    # A longer form settles it: Андрійович is Андрій, never Андрійо.
    assert name_forms.father_given(PATRONYMICS, "Андрійович", set()) == "Андрій"
    assert name_forms.father_given(PATRONYMICS, "Васильович", set()) == "Василь"
    # Exact rows first: Миколайович is Микола (no ending gives it).
    assert name_forms.father_given(PATRONYMICS, "Миколайович", set()) == "Микола"
    # A name a more specific rule treats otherwise is no candidate: Микола's patronymic is
    # Миколайович, so Миколович is not his.
    assert "Микола" not in name_forms.father_candidates(PATRONYMICS, "Миколович")


def test_a_one_letter_feminine_ending_also_fits_a_surname_the_same_for_both():
    # Сковорода could be Сковородий's wife's or the same for both: only the workspace says.
    assert set(name_forms.masculine_candidates(SURNAMES, "Сковорода")) == {
        "Сковородий",
        "Сковорода",
    }
    assert name_forms.masculine(SURNAMES, "Сковорода", set()) is None
    assert name_forms.masculine(SURNAMES, "Сковорода", {"сковорода"}) == "Сковорода"
    assert name_forms.masculine(SURNAMES, "Біла", {"білий"}) == "Білий"


def test_surname_for_goes_by_the_two_sexes():
    assert name_forms.surname_for(SURNAMES, "Ковальський", "male", "female", set()) == "Ковальська"
    assert name_forms.surname_for(SURNAMES, "Ковальська", "female", "female", set()) == "Ковальська"
    assert name_forms.surname_for(SURNAMES, "Ковальська", "female", "male", set()) == "Ковальський"
    assert name_forms.surname_for(SURNAMES, "Ковальський", "male", "male", set()) == "Ковальський"
    assert name_forms.surname_for(SURNAMES, None, "male", "female", set()) is None


@pytest.mark.parametrize(
    ("patronymic", "sex"),
    [
        # By the default rules' forms.
        ("Тарасович", "male"),
        ("Тарасівна", "female"),
        ("Андріївна", "female"),
        ("Сергеевна", "female"),
        ("Ілліч", "male"),
        ("ТАРАСІВНА", "female"),
        # By the grammar's endings, where no rule's form ends it.
        ("Ивановна", "female"),
        ("Петровна", "female"),
        ("Кузьмич", "male"),
        ("Ильинична", "female"),
        ("Фомінічна", "female"),
        ("Лукич", "male"),
        ("Tarasivna", "female"),
        ("Ivanovych", "male"),
        ("Ivanovich", "male"),
        # Nothing to go by.
        ("Коваль", None),
        ("", None),
        (None, None),
        ("ич", None),
    ],
)
def test_the_patronymic_tells_the_sex(patronymic, sex):
    assert name_forms.sex_from_patronymic(PATRONYMICS, patronymic) == sex


def test_the_archive_rules_tell_the_sex_where_the_grammar_cannot():
    own = [PatronymicRule("ending", "", "енко", "енкова")]
    assert name_forms.sex_from_patronymic(own, "Петренко") == "male"
    assert name_forms.sex_from_patronymic(own, "Петренкова") == "female"
    # A son's and a daughter's form of one length that both end it: no answer.
    both = [PatronymicRule("ending", "x", "ова", "ова")]
    assert name_forms.sex_from_patronymic(both, "Петрова") is None
