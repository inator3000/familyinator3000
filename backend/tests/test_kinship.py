"""Kinship names, the coefficient of relationship and the chain, on fictional
families built straight into ``FamilyGraph``."""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from itertools import pairwise
from uuid import UUID, uuid5

import pytest

from app.domain.graph import ChildLink, FamilyGraph, FamilyNode
from app.domain.kinship import KinshipEngine

NAMESPACE = UUID("6f1f3c52-27a4-4c55-9d43-2b8f3a7f0c11")


@dataclass
class Family:
    """People and families by key; the engine takes them as they are."""

    sex: dict[UUID, str] = field(default_factory=dict)
    nodes: list[FamilyNode] = field(default_factory=list)
    kinds: dict[UUID, str] = field(default_factory=dict)
    ended: set[UUID] = field(default_factory=set)
    ids: dict[str, UUID] = field(default_factory=dict)
    families: dict[str, UUID] = field(default_factory=dict)

    def __getitem__(self, key: str) -> UUID:
        return self.ids[key]

    def people(self, **sexes: str) -> None:
        for key, sex in sexes.items():
            self.ids[key] = uuid5(NAMESPACE, key)
            self.sex[self.ids[key]] = sex

    def union(
        self,
        key: str,
        partner1: str | None,
        partner2: str | None,
        children: tuple = (),
        *,
        kind: str = "married",
        ended: bool = False,
    ) -> None:
        """``children``: keys, or ``(key, relation1, relation2)``."""

        family_id = uuid5(NAMESPACE, f"family:{key}")
        links = []
        for position, child in enumerate(children):
            child_key, relation1, relation2 = (
                (child, "birth", "birth") if isinstance(child, str) else child
            )
            links.append(ChildLink(self[child_key], position, relation1, relation2))
        self.nodes.append(
            FamilyNode(
                family_id,
                self[partner1] if partner1 else None,
                self[partner2] if partner2 else None,
                tuple(links),
                len(self.nodes),
            )
        )
        self.kinds[family_id] = kind
        if ended:
            self.ended.add(family_id)
        self.families[key] = family_id

    def engine(self, **sexes: str) -> KinshipEngine:
        sex = {**self.sex, **{self[key]: value for key, value in sexes.items()}}
        return KinshipEngine(FamilyGraph(self.nodes), sex, self.kinds, self.ended)

    def name(self, home: str, other: str, **sexes: str) -> str | None:
        kinship = self.engine(**sexes).relation(self[home], self[other])
        return kinship.name if kinship else None

    def coefficient(self, home: str, other: str) -> str | None:
        kinship = self.engine().relation(self[home], self[other])
        assert kinship is not None
        value = kinship.coefficient
        return None if value is None else str(value)


def olha_family() -> Family:
    """Olha's family: five generations above her, a half-uncle and half-sister,
    an adopted brother, an adoptive grandmother, in-laws on both sides."""

    f = Family()
    f.people(
        hryhorii="male", paraskeviia="female",
        fedir="male", kateryna="female",
        mykola="male", hanna="female", marko="male",
        stepan="male", yevheniia="female", vira="female", lidiia="female",
        andrii="male", natalia="female", liudmyla="female", iryna="female", mark="male",
        taras="male", oryna="female", hlib="male", svitlana="female",
        olha="female", bohdan="male", inna="female", ostap="male", marta="female",
        maksym="male", alla="female", yaroslav="male",
        orest="male", yurii="male", zoia="female",
        ihor="male", pavlo="male", serhii="male", oleh="male",
        oleksii="male", borys="male", tamara="female", sofiia="female", viktor="male",
        daria="female", dmytro="male", ruslan="male", ernest="male",
        gennadii="male", lev="male", ella="female",
    )  # fmt: skip
    f.union("hryhorii", "hryhorii", "paraskeviia", ("fedir",))
    f.union("fedir", "fedir", "kateryna", ("mykola", "marko"))
    f.union("mykola", "mykola", "hanna", ("stepan", "lidiia"))
    f.union("stepan", "stepan", "yevheniia", ("andrii", "iryna", "mark"))
    f.union("stepan2", "stepan", "vira", ("taras",))
    f.union("taras", "taras", None, ("yaroslav",))
    f.union("lidiia", None, "lidiia", ("ihor",))
    f.union("ihor", "ihor", None, ("pavlo",))
    f.union("pavlo", "pavlo", None, ("serhii",))
    f.union("serhii", "serhii", None, ("oleh",))
    # Natalia was adopted by Oryna alone.
    f.union("oryna", None, "oryna", (("natalia", "adopted", "adopted"),))
    f.union(
        "andrii",
        "andrii",
        "natalia",
        ("olha", "bohdan", "inna", ("ostap", "adopted", "adopted")),
    )
    f.union("liudmyla", "andrii", "liudmyla", ("marta",), ended=True)
    f.union("gennadii", "gennadii", "liudmyla", ())
    f.union("gennadii0", "gennadii", "ella", ("lev",))
    f.union("iryna", "hlib", "iryna", ("maksym", "alla"))
    f.union("maksym", "maksym", None, ("zoia",))
    f.union("alla", "ruslan", "alla", ())
    f.union("mark", "mark", "svitlana", ())
    f.union("bohdan", "bohdan", "daria", ("orest",))
    f.union("orest", "orest", None, ("yurii",))
    f.union("inna", "dmytro", "inna", ())
    f.union("olha", "oleksii", "olha", ())
    f.union("borys", "borys", "tamara", ("oleksii", "sofiia", "viktor"))
    f.union("sofiia", "ernest", "sofiia", ())
    return f


OLHA = olha_family()

# (home, other, name for a man, for a woman, for an unknown sex)
# fmt: off
NAMES = [
    # blood, straight up and down
    ("olha", "andrii", "father", "mother", "parent"),
    ("olha", "stepan", "grandfather", "grandmother", "grandparent"),
    ("olha", "mykola", "great-grandfather", "great-grandmother", "great-grandparent"),
    ("olha", "fedir", "great-great-grandfather", "great-great-grandmother", "great-great-grandparent"),
    ("olha", "hryhorii", "3rd great-grandfather", "3rd great-grandmother", "3rd great-grandparent"),
    ("andrii", "olha", "son", "daughter", "child"),
    ("stepan", "olha", "grandson", "granddaughter", "grandchild"),
    ("mykola", "olha", "great-grandson", "great-granddaughter", "great-grandchild"),
    ("hryhorii", "olha", "3rd great-grandson", "3rd great-granddaughter", "3rd great-grandchild"),
    # siblings, aunts and uncles, nieces and nephews
    ("olha", "bohdan", "brother", "sister", "sibling"),
    ("olha", "marta", "half-brother", "half-sister", "half-sibling"),
    ("olha", "iryna", "uncle", "aunt", "aunt or uncle"),
    ("olha", "taras", "half-uncle", "half-aunt", "half-aunt or uncle"),
    ("olha", "lidiia", "great-uncle", "great-aunt", "great-aunt or uncle"),
    ("olha", "marko", "great-great-uncle", "great-great-aunt", "great-great-aunt or uncle"),
    ("olha", "orest", "nephew", "niece", "niece or nephew"),
    ("olha", "yurii", "great-nephew", "great-niece", "great-niece or nephew"),
    # cousins
    ("olha", "maksym", "first cousin", "first cousin", "first cousin"),
    ("olha", "zoia", "first cousin once removed", "first cousin once removed", "first cousin once removed"),
    ("zoia", "olha", "first cousin once removed", "first cousin once removed", "first cousin once removed"),
    ("olha", "yaroslav", "half first cousin", "half first cousin", "half first cousin"),
    ("olha", "pavlo", "second cousin", "second cousin", "second cousin"),
    ("olha", "oleh", "second cousin twice removed", "second cousin twice removed", "second cousin twice removed"),
    # adopted
    ("olha", "ostap", "adoptive brother", "adoptive sister", "adoptive sibling"),
    ("natalia", "oryna", "adoptive father", "adoptive mother", "adoptive parent"),
    ("oryna", "natalia", "adopted son", "adopted daughter", "adopted child"),
    ("olha", "oryna", "grandfather (adoptive)", "grandmother (adoptive)", "grandparent (adoptive)"),
    # partners
    ("olha", "oleksii", "husband", "wife", "spouse"),
    ("andrii", "liudmyla", "ex-husband", "ex-wife", "ex-spouse"),
    # step
    ("marta", "gennadii", "stepfather", "stepmother", "step-parent"),
    ("olha", "liudmyla", "stepfather", "stepmother", "step-parent"),
    ("liudmyla", "olha", "stepson", "stepdaughter", "stepchild"),
    ("marta", "lev", "stepbrother", "stepsister", "stepsibling"),
    # in-laws: the partner's relatives
    ("olha", "borys", "father-in-law", "mother-in-law", "parent-in-law"),
    ("olha", "viktor", "brother-in-law", "sister-in-law", "sibling-in-law"),
    ("oleksii", "maksym", "wife's first cousin", "wife's first cousin", "wife's first cousin"),
    ("oleksii", "stepan", "wife's grandfather", "wife's grandmother", "wife's grandparent"),
    # in-laws: the relatives' partners
    ("andrii", "oleksii", "son-in-law", "daughter-in-law", "child-in-law"),
    ("olha", "dmytro", "brother-in-law", "sister-in-law", "sibling-in-law"),
    ("olha", "hlib", "uncle by marriage", "aunt by marriage", "aunt or uncle by marriage"),
    ("bohdan", "svitlana", "uncle by marriage", "aunt by marriage", "aunt or uncle by marriage"),
    ("olha", "ruslan", "first cousin's husband", "first cousin's wife", "first cousin's spouse"),
    # further
    ("olha", "ernest", "relative by marriage", "relative by marriage", "relative by marriage"),
]
# fmt: on


@pytest.mark.parametrize(("home", "other", "male", "female", "unknown"), NAMES)
def test_names_follow_the_other_persons_sex(home, other, male, female, unknown):
    assert OLHA.name(home, other, **{other: "male"}) == male
    assert OLHA.name(home, other, **{other: "female"}) == female
    assert OLHA.name(home, other, **{other: "unknown"}) == unknown
    assert OLHA.name(home, other, **{other: "other"}) == unknown


def test_the_partner_word_in_an_in_law_name_follows_the_partners_sex():
    assert OLHA.name("olha", "tamara") == "mother-in-law"
    assert OLHA.name("olha", "sofiia") == "sister-in-law"
    assert OLHA.name("oleksii", "maksym", olha="male") == "husband's first cousin"
    assert OLHA.name("oleksii", "maksym", olha="unknown") == "spouse's first cousin"


def test_a_partner_outside_marriage_is_a_partner_and_an_ended_family_an_ex():
    f = Family()
    f.people(anton="male", bella="female", chrys="unknown", dina="female")
    f.union("ab", "anton", "bella", kind="partners")
    f.union("ac", "anton", "chrys", kind="unknown", ended=True)
    f.union("ad", "anton", "dina", ended=True)
    assert f.name("anton", "bella") == "partner"
    assert f.name("anton", "chrys") == "ex-partner"
    assert f.name("anton", "dina") == "ex-wife"
    assert f.name("dina", "anton") == "ex-husband"


def test_a_mothers_husband_is_a_step_parent_and_his_other_children_stepsiblings():
    f = Family()
    f.people(arsen="male", larysa="female", nina="female", ella="female", lev="male")
    # Nina is Larysa's daughter, her father unknown; Arsen is Larysa's husband.
    f.union("larysa0", None, "larysa", ("nina",))
    f.union("arsen", "arsen", "larysa")
    f.union("arsen0", "arsen", "ella", ("lev",))
    assert f.name("nina", "arsen") == "stepfather"
    assert f.name("arsen", "nina") == "stepdaughter"
    assert f.name("nina", "larysa") == "mother"
    assert f.name("nina", "lev") == "stepbrother"
    assert f.name("lev", "nina") == "stepsister"


def test_a_foster_link_reads_foster():
    f = Family()
    f.people(zakhar="male", raisa="female", matvii="male", ivanko="male")
    f.union("zakhar", "zakhar", "raisa", (("matvii", "foster", "foster"),))
    f.union("matvii", "matvii", None, ("ivanko",))
    assert f.name("matvii", "zakhar") == "foster father"
    assert f.name("zakhar", "matvii") == "foster son"
    assert f.name("ivanko", "raisa") == "grandmother (foster)"


def test_a_birth_line_wins_over_an_adoptive_line_of_the_same_length():
    f = Family()
    f.people(zakhar="male", ola="female", alina="female", sofiia="female", matvii="male", h="male")
    # H was born to Alina and adopted by her sister Sofiia and Matvii; the adoptive
    # family is recorded first.
    f.union("sofiia", "matvii", "sofiia", (("h", "adopted", "adopted"),))
    f.union("zakhar", "zakhar", "ola", ("sofiia", "alina"))
    f.union("alina", None, "alina", ("h",))
    assert f.name("h", "zakhar") == "grandfather"
    assert f.name("h", "ola") == "grandmother"
    assert f.name("h", "sofiia") == "adoptive mother"
    assert f.coefficient("h", "zakhar") == "1/4"


def test_an_ended_partnership_gives_no_in_law_word_on_either_side():
    f = Family()
    f.people(h="male", wife="female", daughter="female", son_in_law="male", father_in_law="male")
    f.union("h", "h", "wife", ("daughter",))
    f.union("daughter", "son_in_law", "daughter", ended=True)
    f.union("wife", "father_in_law", None, ("wife",))
    assert f.name("h", "son_in_law") == "daughter's ex-husband"
    assert f.name("son_in_law", "h") == "ex-wife's father"
    f.ended.discard(f.families["daughter"])
    assert f.name("h", "son_in_law") == "son-in-law"
    assert f.name("son_in_law", "h") == "father-in-law"


def half_aunt_and_adopted_cousin() -> Family:
    """Matvii's half-aunt Olha (his grandfather Zakhar's daughter by Hanna) and her
    partner Taras; his first cousin Iryna, adopted by his uncle Stepan, and her partner
    Bohdan."""

    f = Family()
    f.people(
        zakhar="male", ola="female", hanna="female", mykola="male", stepan="male",
        matvii="male", olha="female", taras="male", iryna="female", bohdan="male",
    )  # fmt: skip
    f.union("zakhar", "zakhar", "ola", ("mykola", "stepan"))
    f.union("zakhar2", "zakhar", "hanna", ("olha",))
    f.union("mykola", "mykola", None, ("matvii",))
    f.union("olha", "taras", "olha", ())
    f.union("stepan", "stepan", None, (("iryna", "adopted", "adopted"),))
    f.union("iryna", "bohdan", "iryna", ())
    return f


@pytest.mark.parametrize(
    ("other", "male", "female", "unknown"),
    [
        (
            "taras",
            "half-uncle by marriage",
            "half-aunt by marriage",
            "half-aunt or uncle by marriage",
        ),
        (
            "bohdan",
            "first cousin's husband (adoptive)",
            "first cousin's wife (adoptive)",
            "first cousin's spouse (adoptive)",
        ),
    ],
)
def test_a_half_or_legal_relatives_partner_keeps_the_half_and_the_suffix(
    other, male, female, unknown
):
    f = half_aunt_and_adopted_cousin()
    assert f.name("matvii", other, **{other: "male"}) == male
    assert f.name("matvii", other, **{other: "female"}) == female
    assert f.name("matvii", other, **{other: "unknown"}) == unknown


def test_unconnected_people_have_no_kinship():
    f = Family()
    f.people(anton="male", bella="female", zinaida="female")
    f.union("ab", "anton", "bella")
    assert f.name("anton", "zinaida") is None
    assert f.name("anton", "anton") is None


def test_the_ordinals_go_on_past_the_third():
    f = Family()
    keys = [f"g{n}" for n in range(16)]
    f.people(**dict.fromkeys(keys, "male"))
    for upper, lower in pairwise(keys):
        f.union(upper, upper, None, (lower,))
    # Two lines below g3: a{n} and b{n} are nth cousins.
    f.people(**{f"a{n}": "male" for n in range(14)}, **{f"b{n}": "male" for n in range(14)})
    f.union("split", "g3", None, ("a0", "b0"))
    for side in "ab":
        for n in range(13):
            f.union(f"{side}{n}", f"{side}{n}", None, (f"{side}{n + 1}",))
    assert f.name("g15", "g0") == "13th great-grandfather"
    assert f.name("g14", "g0") == "12th great-grandfather"
    assert f.name("g6", "g0") == "4th great-grandfather"
    assert f.name("a12", "b12") == "12th cousin"
    assert f.name("a11", "b11") == "11th cousin"
    assert f.name("a4", "b4") == "4th cousin"
    assert f.name("a3", "b3") == "third cousin"
    assert f.name("a4", "b7") == "4th cousin 3 times removed"
    assert f.name("g0", "g5") == "3rd great-grandson"


# -- the coefficient ----------------------------------------------------------------

COEFFICIENTS = [
    ("olha", "andrii", "1/2"),
    ("andrii", "olha", "1/2"),
    ("olha", "bohdan", "1/2"),
    ("olha", "stepan", "1/4"),
    ("olha", "iryna", "1/4"),
    ("olha", "marta", "1/4"),
    ("olha", "maksym", "1/8"),
    ("olha", "pavlo", "1/32"),
    ("olha", "yaroslav", "1/16"),
]


@pytest.mark.parametrize(("home", "other", "coefficient"), COEFFICIENTS)
def test_the_coefficient_of_relationship(home, other, coefficient):
    kinship = OLHA.engine().relation(OLHA[home], OLHA[other])
    assert kinship is not None
    assert str(kinship.coefficient) == coefficient
    assert kinship.blood


@pytest.mark.parametrize(
    "other", ["ostap", "oryna", "oleksii", "borys", "liudmyla", "hlib", "ernest"]
)
def test_in_laws_step_and_adoptive_relatives_have_no_coefficient(other):
    kinship = OLHA.engine().relation(OLHA["olha"], OLHA[other])
    assert kinship is not None
    assert not kinship.coefficient
    assert not kinship.blood


def test_the_coefficient_is_exact_in_the_shallowest_archive():
    f = Family()
    f.people(zakhar="male", lesia="female", raisa="female", matvii="male", iryna="female")
    f.union("first", "zakhar", "lesia", ("matvii",))
    f.union("second", "zakhar", "raisa", ("iryna",))
    assert f.name("matvii", "iryna") == "half-sister"
    assert f.coefficient("matvii", "iryna") == "1/4"
    assert f.coefficient("matvii", "zakhar") == "1/2"


def test_double_first_cousins_count_both_lines():
    f = Family()
    f.people(
        g1="male", g2="female", g3="male", g4="female",
        matvii="male", zakhar="male", raisa="female", lesia="female",
        anna="female", borys="male",
    )  # fmt: skip
    f.union("g12", "g1", "g2", ("matvii", "zakhar"))
    f.union("g34", "g3", "g4", ("raisa", "lesia"))
    f.union("io", "matvii", "raisa", ("anna",))
    f.union("po", "zakhar", "lesia", ("borys",))
    assert f.name("anna", "borys") == "first cousin"
    assert f.coefficient("anna", "borys") == "1/4"


def test_a_cousin_marriage_gets_the_closer_name_and_both_lines():
    f = Family()
    f.people(
        g1="male", g2="female", son1="male", son2="male", w1="female", w2="female",
        zakhar="male", alina="female", matvii="male",
    )  # fmt: skip
    f.union("g", "g1", "g2", ("son1", "son2"))
    f.union("s1", "son1", "w1", ("zakhar",))
    f.union("s2", "son2", "w2", ("alina",))
    f.union("pm", "zakhar", "alina", ("matvii",))
    # son2 is Matvii's grandfather and his father's uncle (a great-uncle).
    assert f.name("matvii", "son2") == "grandfather"
    # 1/4 through Alina, 1/16 through each of g1 and g2.
    assert f.coefficient("matvii", "son2") == "3/8"
    assert f.name("zakhar", "alina") == "wife"
    assert f.coefficient("zakhar", "alina") == "1/8"


def test_an_inbred_parent_shares_more_with_their_children():
    f = Family()
    f.people(
        g1="male", g2="female", s1="male", s2="male", w1="female", w2="female",
        c1="male", c2="female", father="male", mother="female", h="male", sister="female",
    )  # fmt: skip
    f.union("g", "g1", "g2", ("s1", "s2"))
    f.union("s1", "s1", "w1", ("c1",))
    f.union("s2", "s2", "w2", ("c2",))
    # The father's parents are first cousins: his own φ is ½(1 + 1/16).
    f.union("c", "c1", "c2", ("father",))
    f.union("father", "father", "mother", ("h", "sister"))
    assert f.name("h", "father") == "father"
    assert f.coefficient("h", "father") == "17/32"
    assert f.coefficient("h", "sister") == "33/64"
    assert f.coefficient("h", "mother") == "1/2"


def test_a_loop_of_parent_records_does_not_hang_and_has_no_coefficient():
    f = Family()
    f.people(anton="male", bella="female", chrys="male", dmytro="male", outsider="female")
    # Anton is Bella's father and Bella is Anton's mother: a loop.
    f.union("a", "anton", None, ("bella",))
    f.union("b", None, "bella", ("anton",))
    f.union("c", "chrys", "bella", ("dmytro",))
    f.union("o", "outsider", None, ("chrys",))
    engine = f.engine()
    assert engine.graph.is_own_ancestor(f["anton"])
    for home, other in (("anton", "bella"), ("dmytro", "anton"), ("chrys", "dmytro")):
        kinship = engine.relation(f[home], f[other])
        assert kinship is not None, (home, other)
        assert kinship.coefficient is None, (home, other)
        assert not kinship.blood
    # Away from the loop the coefficient is exact.
    assert str(engine.relation(f["outsider"], f["chrys"]).coefficient) == "1/2"


# -- the chain ---------------------------------------------------------------------


def chain(f: Family, start: str, end: str) -> list[str]:
    keys = {value: key for key, value in f.ids.items()}
    return [keys[pid] for pid in f.engine().path(f[start], f[end]).people]


def test_a_second_cousins_chain_runs_through_the_great_grandparents():
    f = OLHA
    found = f.engine().path(f["olha"], f["pavlo"])
    assert found.kinship is not None and found.kinship.name == "second cousin"
    assert chain(f, "olha", "pavlo") == [
        "olha", "andrii", "stepan", "mykola", "lidiia", "ihor", "pavlo",
    ]  # fmt: skip
    assert [(link.kind, link.family_id) for link in found.links] == [
        ("parent", f.families["andrii"]),
        ("parent", f.families["stepan"]),
        ("parent", f.families["mykola"]),
        ("child", f.families["mykola"]),
        ("child", f.families["lidiia"]),
        ("child", f.families["ihor"]),
    ]
    assert [link.from_id for link in found.links] == found.people[:-1]
    assert [link.to_id for link in found.links] == found.people[1:]


def test_a_half_relatives_chain_takes_the_shared_parent():
    assert chain(OLHA, "olha", "yaroslav") == ["olha", "andrii", "stepan", "taras", "yaroslav"]
    assert chain(OLHA, "olha", "marta") == ["olha", "andrii", "marta"]


def test_an_in_laws_chain_runs_through_the_marriage():
    f = OLHA
    assert chain(f, "oleksii", "maksym") == [
        "oleksii", "olha", "andrii", "stepan", "iryna", "maksym",
    ]  # fmt: skip
    found = f.engine().path(f["olha"], f["ruslan"])
    assert [link.kind for link in found.links] == ["parent", "parent", "child", "child", "partner"]
    assert found.links[-1].family_id == f.families["alla"]


def test_a_step_relatives_chain_runs_through_the_parents_family():
    assert chain(OLHA, "marta", "lev") == ["marta", "liudmyla", "gennadii", "lev"]
    assert chain(OLHA, "olha", "liudmyla") == ["olha", "andrii", "liudmyla"]


def test_a_relative_by_marriage_gets_the_shortest_chain():
    found = OLHA.engine().path(OLHA["olha"], OLHA["ernest"])
    assert chain(OLHA, "olha", "ernest") == ["olha", "oleksii", "borys", "sofiia", "ernest"]
    assert [link.kind for link in found.links] == ["partner", "parent", "child", "partner"]


def couple_family() -> Family:
    """Zakhar and Solomiia's daughters Myroslava and Khrystyna are full sisters; Raisa is
    Zakhar's daughter by Oryna; Orest is the couple's adopted son; Ostap is Zakhar's son,
    Solomiia's stepson."""

    f = Family()
    f.people(
        zakhar="male", solomiia="female", oryna="female",
        myroslava="female", khrystyna="female", raisa="female", orest="male", ostap="male",
        nazar="male", matvii="male",
        marko="male", solomiia_v="female", alina="female", lesia="female", bozhena="female",
    )  # fmt: skip
    f.union(
        "zakhar",
        "zakhar",
        "solomiia",
        (
            "myroslava",
            "khrystyna",
            ("orest", "adopted", "adopted"),
        ),
    )
    f.union("zakhar1", "zakhar", None, ("ostap",))
    f.union("zakhar2", "zakhar", "oryna", ("raisa",))
    f.union("myroslava", "nazar", "myroslava", ("marko",))
    f.union("khrystyna", "matvii", "khrystyna", ("solomiia_v",))
    f.union("solomiia_v", None, "solomiia_v", ("alina",))
    f.union("raisa", None, "raisa", ("lesia",))
    f.union("lesia", None, "lesia", ("bozhena",))
    return f


COUPLE = couple_family()


def turn_partners(f: Family, start: str, end: str) -> list[str]:
    keys = {value: key for key, value in f.ids.items()}
    return [keys[pid] for pid in f.engine().path(f[start], f[end]).turn_partners]


def test_a_path_that_turns_at_a_couple_above_full_sisters_names_the_other_partner():
    f = COUPLE
    found = f.engine().path(f["marko"], f["alina"])
    assert found.kinship is not None
    assert found.kinship.name == "first cousin once removed"
    assert found.kinship.coefficient == Fraction(1, 16)
    people = chain(f, "marko", "alina")
    assert people[0:2] == ["marko", "myroslava"] and people[3:] == [
        "khrystyna", "solomiia_v", "alina",
    ]  # fmt: skip
    # The chain climbs through one grandparent; the other one is the turn partner.
    assert {people[2], *turn_partners(f, "marko", "alina")} == {"zakhar", "solomiia"}
    assert len(turn_partners(f, "marko", "alina")) == 1


def test_a_path_that_turns_above_half_sisters_has_no_turn_partner():
    f = COUPLE
    found = f.engine().path(f["marko"], f["bozhena"])
    assert found.kinship is not None
    assert found.kinship.coefficient == Fraction(1, 32)
    assert chain(f, "marko", "bozhena") == [
        "marko", "myroslava", "zakhar", "raisa", "lesia", "bozhena",
    ]  # fmt: skip
    assert turn_partners(f, "marko", "bozhena") == []


def test_full_siblings_name_the_other_parent_and_half_siblings_nobody():
    f = COUPLE
    people = chain(f, "myroslava", "khrystyna")
    assert {people[1], *turn_partners(f, "myroslava", "khrystyna")} == {"zakhar", "solomiia"}
    assert len(turn_partners(f, "myroslava", "khrystyna")) == 1
    assert turn_partners(f, "myroslava", "raisa") == []


@pytest.mark.parametrize(
    ("start", "end"),
    [("marko", "zakhar"), ("zakhar", "marko"), ("zakhar", "solomiia"), ("marko", "myroslava")],
)
def test_a_straight_line_or_a_partner_hop_has_no_turn_partner(start, end):
    assert turn_partners(COUPLE, start, end) == []


def test_an_in_law_and_a_relative_by_marriage_turn_at_the_couple_too():
    f = COUPLE
    found = f.engine().path(f["nazar"], f["khrystyna"])
    assert found.kinship is not None and found.kinship.name == "sister-in-law"
    people = chain(f, "nazar", "khrystyna")
    assert {people[2], *turn_partners(f, "nazar", "khrystyna")} == {"zakhar", "solomiia"}
    by_marriage = f.engine().path(f["nazar"], f["matvii"])
    assert by_marriage.kinship is not None
    assert by_marriage.kinship.name == "relative by marriage"
    people = chain(f, "nazar", "matvii")
    assert {people[2], *turn_partners(f, "nazar", "matvii")} == {"zakhar", "solomiia"}
    assert len(turn_partners(f, "nazar", "matvii")) == 1


def test_an_adopted_child_shares_the_legal_line_but_a_stepchild_does_not():
    f = COUPLE
    people = chain(f, "myroslava", "orest")
    assert {people[1], *turn_partners(f, "myroslava", "orest")} == {"zakhar", "solomiia"}
    assert chain(f, "myroslava", "ostap") == ["myroslava", "zakhar", "ostap"]
    assert turn_partners(f, "myroslava", "ostap") == []


def test_a_turn_partner_is_named_once_when_two_families_give_the_same_parent():
    # Myroslava is Zakhar and Solomiia's daughter and was also adopted by Stepan and Solomiia:
    # her line reaches Solomiia through both families.
    f = couple_family()
    f.people(stepan="male")
    f.union("stepan", "stepan", "solomiia", (("myroslava", "adopted", "adopted"),))
    people = chain(f, "myroslava", "khrystyna")
    assert people[1] == "zakhar"
    assert turn_partners(f, "myroslava", "khrystyna") == ["solomiia"]


def test_a_second_cousins_turn_partner_is_the_other_great_grandparent():
    # Olha's chain to her second cousin turns at Mykola, Hanna's husband.
    assert turn_partners(OLHA, "olha", "pavlo") == ["hanna"]
    assert turn_partners(OLHA, "olha", "yaroslav") == []


def test_no_chain_without_a_connection_and_one_person_for_oneself():
    f = Family()
    f.people(anton="male", zinaida="female")
    f.union("a", "anton", None, ())
    engine = f.engine()
    assert engine.path(f["anton"], f["zinaida"]).people == []
    alone = engine.path(f["anton"], f["anton"])
    assert alone.people == [f["anton"]]
    assert alone.links == []
    assert alone.kinship is None


def test_the_coefficient_is_a_reduced_fraction():
    kinship = OLHA.engine().relation(OLHA["olha"], OLHA["bohdan"])
    assert kinship is not None
    assert kinship.coefficient == Fraction(1, 2)
