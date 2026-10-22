"""Relation names in Ukrainian, over the same terms as the English ones.

The words follow the sex of the person named and, for in-laws, of the partner the
chain goes through (свекруха is a husband's mother, теща a wife's). Collateral
relatives take the noun from the generation gap and the degree from the nearer
generation: дядько, двоюрідний дід, троюрідний брат. Where Ukrainian has no word,
the name is described in the genitive ("двоюрідний брат дружини", "чоловік
двоюрідної сестри"), which is why every noun and adjective here is kept in the
nominative and the genitive. For an unknown sex both words are given ("брат чи
сестра"), except where a neutral one exists (дитина).
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.kinship import (
    ADOPTED,
    ByMarriageTerm,
    KinPartnerTerm,
    LineTerm,
    PartnerKinTerm,
    PartnerTerm,
    StepTerm,
    Term,
)

NOM, GEN = 0, 1

# Nominative → (genitive, grammatically feminine).
NOUNS: dict[str, tuple[str, bool]] = {
    "батько": ("батька", False),
    "мати": ("матері", True),
    "син": ("сина", False),
    "донька": ("доньки", True),
    "дитина": ("дитини", True),
    "дід": ("діда", False),
    "баба": ("баби", True),
    "онук": ("онука", False),
    "онука": ("онуки", True),
    "правнук": ("правнука", False),
    "правнучка": ("правнучки", True),
    "предок": ("предка", False),
    "предкиня": ("предкині", True),
    "нащадок": ("нащадка", False),
    "нащадкиня": ("нащадкині", True),
    "брат": ("брата", False),
    "сестра": ("сестри", True),
    "дядько": ("дядька", False),
    "тітка": ("тітки", True),
    "племінник": ("племінника", False),
    "племінниця": ("племінниці", True),
    "чоловік": ("чоловіка", False),
    "дружина": ("дружини", True),
    "партнер": ("партнера", False),
    "партнерка": ("партнерки", True),
    "усиновлювач": ("усиновлювача", False),
    "усиновлювачка": ("усиновлювачки", True),
    "вітчим": ("вітчима", False),
    "мачуха": ("мачухи", True),
    "пасинок": ("пасинка", False),
    "падчерка": ("падчерки", True),
    "свекор": ("свекра", False),
    "свекруха": ("свекрухи", True),
    "тесть": ("тестя", False),
    "теща": ("тещі", True),
    "дівер": ("дівера", False),
    "зовиця": ("зовиці", True),
    "шурин": ("шурина", False),
    "своячка": ("своячки", True),
    "зять": ("зятя", False),
    "невістка": ("невістки", True),
    "родич": ("родича", False),
    "родичка": ("родички", True),
}

# Masculine nominative → (masculine nom, masculine gen, feminine nom, feminine gen).
ADJECTIVES: dict[str, tuple[str, str, str, str]] = {
    "двоюрідний": ("двоюрідний", "двоюрідного", "двоюрідна", "двоюрідної"),
    "троюрідний": ("троюрідний", "троюрідного", "троюрідна", "троюрідної"),
    "четвероюрідний": ("четвероюрідний", "четвероюрідного", "четвероюрідна", "четвероюрідної"),
    "єдинокровний": ("єдинокровний", "єдинокровного", "єдинокровна", "єдинокровної"),
    "єдиноутробний": ("єдиноутробний", "єдиноутробного", "єдиноутробна", "єдиноутробної"),
    "неповнорідний": ("неповнорідний", "неповнорідного", "неповнорідна", "неповнорідної"),
    "названий": ("названий", "названого", "названа", "названої"),
    "прийомний": ("прийомний", "прийомного", "прийомна", "прийомної"),
    "усиновлений": ("усиновлений", "усиновленого", "усиновлена", "усиновленої"),
    "удочерений": ("удочерений", "удочереного", "удочерена", "удочереної"),
    "зведений": ("зведений", "зведеного", "зведена", "зведеної"),
    "колишній": ("колишній", "колишнього", "колишня", "колишньої"),
}

# The cousin degrees spelled out; past them the number ("5-юрідний").
DEGREES = {2: "двоюрідний", 3: "троюрідний", 4: "четвероюрідний"}
# "пра" is repeated up to three times (прапрапрадід, прапраправнук: five generations);
# further up or down the relative is described by the generation.
MAX_PRA = 3


@dataclass(frozen=True)
class Noun:
    nom: str
    gen: str
    feminine: bool

    @classmethod
    def of(cls, nom: str, pra: int = 0) -> Noun:
        gen, feminine = NOUNS[nom]
        return cls("пра" * pra + nom, "пра" * pra + gen, feminine)


def _adjective(base: str, feminine: bool, case: int) -> str:
    forms = ADJECTIVES.get(base)
    if forms is None:  # a cousin degree past the spelled-out ones: "5-юрідний"
        number = base.removesuffix("-юрідний")
        forms = tuple(f"{number}-юрідн{end}" for end in ("ий", "ого", "а", "ої"))
    return forms[2 * feminine + case]


@dataclass(frozen=True)
class Phrase:
    """Adjectives (by their masculine nominative) and a noun; ``other`` is the second
    noun for an unknown sex, ``tail`` a fixed ending ("за шлюбом")."""

    noun: Noun
    adjectives: tuple[str, ...] = ()
    other: Noun | None = None
    tail: str = ""

    def form(self, case: int) -> str:
        words = [_adjective(a, self.noun.feminine, case) for a in self.adjectives]
        words.append(self.noun.gen if case == GEN else self.noun.nom)
        if self.other is not None:
            words += ["чи", self.other.gen if case == GEN else self.other.nom]
        if self.tail:
            words.append(self.tail)
        return " ".join(words)

    def adding(self, *adjectives: str) -> Phrase:
        return Phrase(self.noun, adjectives + self.adjectives, self.other, self.tail)


def _sex(sex: str | None) -> str:
    return sex if sex in ("male", "female") else "unknown"


def _pick(male: Noun, female: Noun, sex: str | None, neutral: Noun | None = None) -> Phrase:
    """The noun for the sex; for an unknown one the neutral noun or both."""

    match _sex(sex):
        case "male":
            return Phrase(male)
        case "female":
            return Phrase(female)
    return Phrase(neutral) if neutral is not None else Phrase(male, other=female)


def _pair(male: str, female: str, sex: str | None, pra: int = 0) -> Phrase:
    return _pick(Noun.of(male, pra), Noun.of(female, pra), sex)


def _generation(up: bool, generations: int, sex: str | None) -> Phrase:
    """An ancestor (``up``) or a descendant this many generations away, from the
    grandparents' and grandchildren's generation on: дід, прадід …, онук, правнук …"""

    if up:
        pra = generations - 2
        if pra <= MAX_PRA:
            return _pair("дід", "баба", sex, pra)
        phrase = _pair("предок", "предкиня", sex)
    else:
        if generations == 2:
            return _pair("онук", "онука", sex)
        pra = generations - 3  # правнук has one already
        if pra + 1 <= MAX_PRA:
            return _pair("правнук", "правнучка", sex, pra)
        phrase = _pair("нащадок", "нащадкиня", sex)
    return Phrase(phrase.noun, other=phrase.other, tail=f"у {generations}-му поколінні")


def _base(a: int, b: int, sex: str | None) -> Phrase:
    if b == 0:
        return _pair("батько", "мати", sex) if a == 1 else _generation(True, a, sex)
    if a == 0:
        if b == 1:
            return _pick(Noun.of("син"), Noun.of("донька"), sex, Noun.of("дитина"))
        return _generation(False, b, sex)
    gap = a - b
    if gap == 0:
        noun = _pair("брат", "сестра", sex)
    elif gap == 1:
        noun = _pair("дядько", "тітка", sex)
    elif gap == -1:
        noun = _pair("племінник", "племінниця", sex)
    else:
        noun = _generation(gap > 0, abs(gap), sex)
    degree = min(a, b) + (1 if abs(gap) >= 2 else 0)
    if degree == 1:
        return noun
    return noun.adding(DEGREES.get(degree) or f"{degree}-юрідний")


def line_phrase(term: LineTerm) -> tuple[Phrase, str]:
    """The phrase and the suffix that follows any genitive built on it."""

    a, b, sex = term.a, term.b, term.sex
    adopted = bool(term.kinds & ADOPTED)
    if term.kinds and a + b == 1:
        if b == 0:
            if adopted:
                return _pair("усиновлювач", "усиновлювачка", sex), ""
            return _pair("батько", "мати", sex).adding("прийомний"), ""
        child = _pick(Noun.of("син"), Noun.of("донька"), sex, Noun.of("дитина"))
        if not adopted:
            return child.adding("прийомний"), ""
        return child.adding("удочерений" if _sex(sex) == "female" else "усиновлений"), ""
    if term.kinds and a == 1 and b == 1:
        return _pair("брат", "сестра", sex).adding("названий" if adopted else "прийомний"), ""
    phrase = _base(a, b, sex)
    if term.half and a >= 1 and b >= 1:
        if (a, b) == (1, 1):
            shared = _sex(term.apex_sex)
            half = {"male": "єдинокровний", "female": "єдиноутробний"}.get(shared, "неповнорідний")
        else:
            half = "неповнорідний"
        phrase = phrase.adding(half)
    suffix = ""
    if term.kinds:
        suffix = " (за усиновленням)" if adopted else " (прийомна лінія)"
    return phrase, suffix


def partner_phrase(term: PartnerTerm, *, owner: bool = False) -> Phrase:
    """чоловік, колишня партнерка …; ``owner``: the partner as the one whose relative
    is named, where an unknown sex reads "партнера"."""

    if term.married and not (owner and _sex(term.sex) == "unknown"):
        phrase = _pair("чоловік", "дружина", term.sex)
    else:
        phrase = _pick(Noun.of("партнер"), Noun.of("партнерка"), term.sex, Noun.of("партнер"))
    return phrase.adding("колишній") if term.ended else phrase


def _partner_kin(term: PartnerKinTerm) -> str:
    line, partner = term.line, term.partner
    via = _sex(partner.sex)
    if not partner.ended and not line.kinds and via != "unknown":
        if (line.a, line.b) == (1, 0):
            if via == "male":
                return _pair("свекор", "свекруха", line.sex).form(NOM)
            return _pair("тесть", "теща", line.sex).form(NOM)
        if (line.a, line.b) == (1, 1) and not line.half:
            if via == "male":
                return _pair("дівер", "зовиця", line.sex).form(NOM)
            return _pair("шурин", "своячка", line.sex).form(NOM)
    relative, suffix = line_phrase(line)
    return f"{relative.form(NOM)} {partner_phrase(partner, owner=True).form(GEN)}{suffix}"


def _kin_partner(term: KinPartnerTerm) -> str:
    line, partner = term.relative, term.partner
    plain = not partner.ended and not line.kinds and not line.half
    if plain and (line.a, line.b) in ((0, 1), (1, 1)):
        return _pair("зять", "невістка", partner.sex).form(NOM)
    if plain and line.b == 1 and line.a >= 2:
        # An aunt's husband is дядько, a great-uncle's wife двоюрідна баба.
        return _base(line.a, line.b, partner.sex).form(NOM)
    relative, suffix = line_phrase(line)
    return f"{partner_phrase(partner).form(NOM)} {relative.form(GEN)}{suffix}"


def name_uk(term: Term) -> str:
    """The Ukrainian name: "двоюрідний дід", "двоюрідний брат дружини"."""

    if isinstance(term, LineTerm):
        phrase, suffix = line_phrase(term)
        return phrase.form(NOM) + suffix
    if isinstance(term, PartnerTerm):
        return partner_phrase(term).form(NOM)
    if isinstance(term, StepTerm):
        if term.role == "step_parent":
            return _pair("вітчим", "мачуха", term.sex).form(NOM)
        if term.role == "step_child":
            return _pair("пасинок", "падчерка", term.sex).form(NOM)
        return _pair("брат", "сестра", term.sex).adding("зведений").form(NOM)
    if isinstance(term, PartnerKinTerm):
        return _partner_kin(term)
    if isinstance(term, KinPartnerTerm):
        return _kin_partner(term)
    assert isinstance(term, ByMarriageTerm)
    phrase = _pair("родич", "родичка", term.sex)
    return Phrase(phrase.noun, other=phrase.other, tail="за шлюбом").form(NOM)


__all__ = ["name_uk"]
