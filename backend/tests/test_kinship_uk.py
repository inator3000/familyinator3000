"""Relation names in Ukrainian: every English naming case of ``test_kinship`` in
Ukrainian words, for a man, a woman and an unknown sex, plus what only Ukrainian
tells apart (the shared parent of half-siblings, the partner's sex in свекор and
тесть, the genitive of a described in-law)."""

from __future__ import annotations

from itertools import pairwise

import pytest

from app.domain.kinship_uk import name_uk
from tests.test_kinship import OLHA, Family, half_aunt_and_adopted_cousin


def uk(family: Family, home: str, other: str, **sexes: str) -> str | None:
    kinship = family.engine(**sexes).relation(family[home], family[other], name_uk)
    return kinship.name if kinship else None


# (home, other, name for a man, for a woman, for an unknown sex)
# fmt: off
NAMES = [
    # blood, straight up and down
    ("olha", "andrii", "батько", "мати", "батько чи мати"),
    ("olha", "stepan", "дід", "баба", "дід чи баба"),
    ("olha", "mykola", "прадід", "прабаба", "прадід чи прабаба"),
    ("olha", "fedir", "прапрадід", "прапрабаба", "прапрадід чи прапрабаба"),
    ("olha", "hryhorii", "прапрапрадід", "прапрапрабаба", "прапрапрадід чи прапрапрабаба"),
    ("andrii", "olha", "син", "донька", "дитина"),
    ("stepan", "olha", "онук", "онука", "онук чи онука"),
    ("mykola", "olha", "правнук", "правнучка", "правнук чи правнучка"),
    ("hryhorii", "olha", "прапраправнук", "прапраправнучка", "прапраправнук чи прапраправнучка"),
    # siblings, aunts and uncles, nieces and nephews
    ("olha", "bohdan", "брат", "сестра", "брат чи сестра"),
    # Marta shares only her father Andrii with Olha.
    ("olha", "marta", "єдинокровний брат", "єдинокровна сестра", "єдинокровний брат чи сестра"),
    ("olha", "iryna", "дядько", "тітка", "дядько чи тітка"),
    ("olha", "taras", "неповнорідний дядько", "неповнорідна тітка", "неповнорідний дядько чи тітка"),
    ("olha", "lidiia", "двоюрідний дід", "двоюрідна баба", "двоюрідний дід чи баба"),
    ("olha", "marko", "двоюрідний прадід", "двоюрідна прабаба", "двоюрідний прадід чи прабаба"),
    ("olha", "orest", "племінник", "племінниця", "племінник чи племінниця"),
    # a sibling's grandchild
    ("olha", "yurii", "двоюрідний онук", "двоюрідна онука", "двоюрідний онук чи онука"),
    # cousins
    ("olha", "maksym", "двоюрідний брат", "двоюрідна сестра", "двоюрідний брат чи сестра"),
    # a first cousin once removed: down (a2 b3) and up (a3 b2)
    ("olha", "zoia", "двоюрідний племінник", "двоюрідна племінниця", "двоюрідний племінник чи племінниця"),
    ("zoia", "olha", "двоюрідний дядько", "двоюрідна тітка", "двоюрідний дядько чи тітка"),
    # a first cousin twice removed, up (a4 b2)
    ("yurii", "maksym", "троюрідний дід", "троюрідна баба", "троюрідний дід чи баба"),
    ("olha", "yaroslav", "неповнорідний двоюрідний брат", "неповнорідна двоюрідна сестра",
     "неповнорідний двоюрідний брат чи сестра"),
    ("olha", "pavlo", "троюрідний брат", "троюрідна сестра", "троюрідний брат чи сестра"),
    ("olha", "oleh", "четвероюрідний онук", "четвероюрідна онука", "четвероюрідний онук чи онука"),
    # adopted
    ("olha", "ostap", "названий брат", "названа сестра", "названий брат чи сестра"),
    ("natalia", "oryna", "усиновлювач", "усиновлювачка", "усиновлювач чи усиновлювачка"),
    ("oryna", "natalia", "усиновлений син", "удочерена донька", "усиновлена дитина"),
    ("olha", "oryna", "дід (за усиновленням)", "баба (за усиновленням)",
     "дід чи баба (за усиновленням)"),
    # partners
    ("olha", "oleksii", "чоловік", "дружина", "чоловік чи дружина"),
    ("andrii", "liudmyla", "колишній чоловік", "колишня дружина", "колишній чоловік чи дружина"),
    # step
    ("marta", "gennadii", "вітчим", "мачуха", "вітчим чи мачуха"),
    ("olha", "liudmyla", "вітчим", "мачуха", "вітчим чи мачуха"),
    ("liudmyla", "olha", "пасинок", "падчерка", "пасинок чи падчерка"),
    ("marta", "lev", "зведений брат", "зведена сестра", "зведений брат чи сестра"),
    # in-laws: the partner's relatives (Olha's husband Oleksii; Oleksii's wife Olha)
    ("olha", "borys", "свекор", "свекруха", "свекор чи свекруха"),
    ("olha", "viktor", "дівер", "зовиця", "дівер чи зовиця"),
    ("oleksii", "andrii", "тесть", "теща", "тесть чи теща"),
    ("oleksii", "bohdan", "шурин", "своячка", "шурин чи своячка"),
    ("oleksii", "maksym", "двоюрідний брат дружини", "двоюрідна сестра дружини",
     "двоюрідний брат чи сестра дружини"),
    ("oleksii", "stepan", "дід дружини", "баба дружини", "дід чи баба дружини"),
    # in-laws: the relatives' partners
    ("andrii", "oleksii", "зять", "невістка", "зять чи невістка"),
    ("olha", "dmytro", "зять", "невістка", "зять чи невістка"),
    ("olha", "hlib", "дядько", "тітка", "дядько чи тітка"),
    ("bohdan", "svitlana", "дядько", "тітка", "дядько чи тітка"),
    ("olha", "ruslan", "чоловік двоюрідної сестри", "дружина двоюрідної сестри",
     "чоловік чи дружина двоюрідної сестри"),
    # further
    ("olha", "ernest", "родич за шлюбом", "родичка за шлюбом", "родич чи родичка за шлюбом"),
]
# fmt: on


@pytest.mark.parametrize(("home", "other", "male", "female", "unknown"), NAMES)
def test_ukrainian_names_follow_the_other_persons_sex(home, other, male, female, unknown):
    assert uk(OLHA, home, other, **{other: "male"}) == male
    assert uk(OLHA, home, other, **{other: "female"}) == female
    assert uk(OLHA, home, other, **{other: "unknown"}) == unknown
    assert uk(OLHA, home, other, **{other: "other"}) == unknown


def test_the_english_names_are_the_default():
    kinship = OLHA.engine().relation(OLHA["olha"], OLHA["lidiia"])
    assert kinship is not None and kinship.name == "great-aunt"


def test_half_siblings_are_named_by_the_parent_they_share():
    f = Family()
    f.people(
        zakhar="male", lesia="female", raisa="female", matvii="male", iryna="female",
        alina="female", taras="male", lev="male", chrys="unknown", ada="female", bo="male",
    )  # fmt: skip
    # Matvii and Iryna share their father Zakhar; Matvii and Lev their mother Lesia.
    f.union("first", "zakhar", "lesia", ("matvii",))
    f.union("second", "zakhar", "raisa", ("iryna",))
    f.union("third", "taras", "lesia", ("lev",))
    # Ada and Bo share Chrys, whose sex is unknown.
    f.union("c1", "chrys", "alina", ("ada",))
    f.union("c2", "chrys", None, ("bo",))
    assert uk(f, "matvii", "iryna") == "єдинокровна сестра"
    assert uk(f, "iryna", "matvii") == "єдинокровний брат"
    assert uk(f, "matvii", "lev") == "єдиноутробний брат"
    assert uk(f, "lev", "matvii", matvii="female") == "єдиноутробна сестра"
    assert uk(f, "ada", "bo") == "неповнорідний брат"
    assert uk(f, "bo", "ada", ada="unknown") == "неповнорідний брат чи сестра"


def test_the_partner_word_in_an_in_law_name_follows_the_partners_sex():
    assert uk(OLHA, "olha", "tamara") == "свекруха"
    assert uk(OLHA, "olha", "sofiia") == "зовиця"
    # Oleksii's partner Olha as a man: his in-laws are a husband's relatives.
    assert uk(OLHA, "oleksii", "andrii", olha="male") == "свекор"
    assert uk(OLHA, "oleksii", "inna", olha="male") == "зовиця"
    assert uk(OLHA, "oleksii", "maksym", olha="male") == "двоюрідний брат чоловіка"
    # Of no known sex, the partner is "партнер".
    assert uk(OLHA, "oleksii", "andrii", olha="unknown") == "батько партнера"
    assert uk(OLHA, "oleksii", "bohdan", olha="unknown") == "брат партнера"
    assert uk(OLHA, "oleksii", "maksym", olha="unknown") == "двоюрідний брат партнера"


def test_a_partner_outside_marriage_is_a_partner_and_an_ended_family_a_former_one():
    f = Family()
    f.people(anton="male", bella="female", chrys="unknown", dina="female")
    f.union("ab", "anton", "bella", kind="partners")
    f.union("ac", "anton", "chrys", kind="unknown", ended=True)
    f.union("ad", "anton", "dina", ended=True)
    assert uk(f, "anton", "bella") == "партнерка"
    assert uk(f, "bella", "anton") == "партнер"
    assert uk(f, "anton", "chrys") == "колишній партнер"
    assert uk(f, "anton", "dina") == "колишня дружина"
    assert uk(f, "dina", "anton") == "колишній чоловік"


def test_a_mothers_husband_is_a_stepfather_and_his_other_children_step_siblings():
    f = Family()
    f.people(arsen="male", larysa="female", nina="female", ella="female", lev="male")
    f.union("larysa0", None, "larysa", ("nina",))
    f.union("arsen", "arsen", "larysa")
    f.union("arsen0", "arsen", "ella", ("lev",))
    assert uk(f, "nina", "arsen") == "вітчим"
    assert uk(f, "arsen", "nina") == "падчерка"
    assert uk(f, "nina", "larysa") == "мати"
    assert uk(f, "nina", "lev") == "зведений брат"
    assert uk(f, "lev", "nina") == "зведена сестра"


def test_a_foster_line_reads_foster():
    f = Family()
    f.people(zakhar="male", raisa="female", matvii="male", ivanko="male", olia="female")
    f.union(
        "zakhar", "zakhar", "raisa", (("matvii", "foster", "foster"), ("olia", "foster", "foster"))
    )
    f.union("matvii", "matvii", None, ("ivanko",))
    assert uk(f, "matvii", "zakhar") == "прийомний батько"
    assert uk(f, "matvii", "raisa") == "прийомна мати"
    assert uk(f, "zakhar", "matvii") == "прийомний син"
    assert uk(f, "zakhar", "olia") == "прийомна донька"
    assert uk(f, "zakhar", "olia", olia="unknown") == "прийомна дитина"
    assert uk(f, "matvii", "olia") == "прийомна сестра"
    assert uk(f, "ivanko", "raisa") == "баба (прийомна лінія)"


def test_an_ended_partnership_gives_no_in_law_word_and_declines_the_ex():
    f = Family()
    f.people(h="male", wife="female", daughter="female", son_in_law="male", father_in_law="male")
    f.union("h", "h", "wife", ("daughter",))
    f.union("daughter", "son_in_law", "daughter", ended=True)
    f.union("wife", "father_in_law", None, ("wife",))
    assert uk(f, "h", "son_in_law") == "колишній чоловік доньки"
    assert uk(f, "son_in_law", "h") == "батько колишньої дружини"
    f.ended.discard(f.families["daughter"])
    assert uk(f, "h", "son_in_law") == "зять"
    assert uk(f, "son_in_law", "h") == "тесть"


def test_described_in_laws_put_the_relative_in_the_genitive():
    f = Family()
    f.people(
        g="male", gw="female", s1="male", s2="male", w2="female",
        zakhar="male", hanna="female", cousin="female", cousin_husband="male",
        brother="male", brother_wife="female", half_brother="male", hb_wife="female",
        other_mother="female", adopted_cousin="female", ac_husband="male",
        gg="male", great_uncle="male", gu_wife="female",
    )  # fmt: skip
    f.union("gg", "gg", None, ("g", "great_uncle"))
    f.union("g", "g", "gw", ("s1", "s2"))
    f.union("s1", "s1", None, ("zakhar",))
    f.union("s2", "s2", "w2", ("cousin", ("adopted_cousin", "adopted", "adopted")))
    f.union("zakhar", "zakhar", "hanna", ("brother",))
    f.union("cousin", "cousin_husband", "cousin", ())
    f.union("ac", "ac_husband", "adopted_cousin", ())
    f.union("brother", "brother", "brother_wife", ())
    f.union("half", "zakhar", "other_mother", ("half_brother",))
    f.union("hb", "half_brother", "hb_wife", ())
    f.union("gu", "great_uncle", "gu_wife", ())
    # Hanna's husband Zakhar: a husband's relatives.
    assert uk(f, "hanna", "cousin") == "двоюрідна сестра чоловіка"
    assert uk(f, "hanna", "s2") == "дядько чоловіка"
    assert uk(f, "hanna", "g") == "дід чоловіка"
    # The partners of Zakhar's relatives.
    assert uk(f, "zakhar", "cousin_husband") == "чоловік двоюрідної сестри"
    assert uk(f, "zakhar", "ac_husband") == "чоловік двоюрідної сестри (за усиновленням)"
    assert uk(f, "zakhar", "w2") == "тітка"
    assert uk(f, "zakhar", "gu_wife") == "двоюрідна баба"
    assert uk(f, "zakhar", "gu_wife", gu_wife="unknown") == "двоюрідний дід чи баба"
    assert uk(f, "brother", "hb_wife") == "дружина єдинокровного брата"
    assert (
        uk(f, "brother", "hb_wife", half_brother="unknown")
        == "дружина єдинокровного брата чи сестри"
    )
    # A brother's wife and a half-brother's: one word, one described.
    assert uk(f, "half_brother", "brother_wife") == "дружина єдинокровного брата"
    assert uk(f, "hb_wife", "brother") == "єдинокровний брат чоловіка"


def test_the_path_is_named_in_the_namers_words():
    found = OLHA.engine().path(OLHA["olha"], OLHA["pavlo"], name_uk)
    assert found.kinship is not None and found.kinship.name == "троюрідний брат"
    english = OLHA.engine().path(OLHA["olha"], OLHA["pavlo"])
    assert english.kinship is not None and english.kinship.name == "second cousin"
    assert found.people == english.people


def test_beyond_three_pra_and_the_fourth_degree_the_name_is_described():
    f = Family()
    keys = [f"g{n}" for n in range(16)]
    f.people(**dict.fromkeys(keys, "male"))
    for upper, lower in pairwise(keys):
        f.union(upper, upper, None, (lower,))
    f.people(**{f"a{n}": "male" for n in range(14)}, **{f"b{n}": "male" for n in range(14)})
    f.union("split", "g3", None, ("a0", "b0"))
    for side in "ab":
        for n in range(13):
            f.union(f"{side}{n}", f"{side}{n}", None, (f"{side}{n + 1}",))
    assert uk(f, "g5", "g0") == "прапрапрадід"
    assert uk(f, "g6", "g0") == "предок у 6-му поколінні"
    assert uk(f, "g6", "g0", g0="female") == "предкиня у 6-му поколінні"
    assert uk(f, "g15", "g0", g0="unknown") == "предок чи предкиня у 15-му поколінні"
    assert uk(f, "g0", "g5") == "прапраправнук"
    assert uk(f, "g0", "g6") == "нащадок у 6-му поколінні"
    assert uk(f, "a3", "b3") == "четвероюрідний брат"
    assert uk(f, "a4", "b4") == "5-юрідний брат"
    assert uk(f, "a12", "b12", b12="female") == "13-юрідна сестра"
    assert uk(f, "a4", "b7") == "6-юрідний правнук"


def test_a_half_or_legal_relatives_partner_is_described_with_the_half_and_the_suffix():
    f = half_aunt_and_adopted_cousin()
    assert uk(f, "matvii", "taras") == "чоловік неповнорідної тітки"
    assert uk(f, "matvii", "taras", taras="female") == "дружина неповнорідної тітки"
    assert uk(f, "matvii", "taras", olha="male") == "чоловік неповнорідного дядька"
    assert uk(f, "matvii", "bohdan") == "чоловік двоюрідної сестри (за усиновленням)"
    assert uk(f, "matvii", "bohdan", bohdan="unknown") == (
        "чоловік чи дружина двоюрідної сестри (за усиновленням)"
    )
