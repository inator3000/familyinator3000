"""Name forms from a workspace's rules: a child's patronymic from the father's given
name, a surname in the other sex's form, and the way back (a father's given name from a
child's patronymic, a masculine surname from a feminine one).

Every name and ending comes from the rules, which are data the members edit; nothing
here knows a name. One exception: ``sex_from_patronymic`` falls back to a fixed East Slavic
grammar of patronymic endings (not editable) where no rule's form ends the patronymic; it
only suggests, never sets. Matching is NFC and case-insensitive. An exact name beats an ending,
and a longer ending beats a shorter one. Results keep the input's capitalisation."""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from app.domain.names import script

Kind = Literal["exact", "ending"]


@dataclass(frozen=True)
class PatronymicRule:
    """``exact``: the father's given name ``name`` gives ``son`` / ``daughter`` whole.
    ``ending``: a name ending in ``name`` ('' for any) has it replaced by ``son`` /
    ``daughter``."""

    kind: Kind
    name: str
    son: str
    daughter: str


@dataclass(frozen=True)
class SurnameRule:
    """A masculine ending and the feminine ending that replaces it."""

    masculine: str
    feminine: str


@dataclass(frozen=True)
class Forms:
    """A name in both sexes' forms."""

    male: str
    female: str


def name_key(text: str) -> str:
    """What two spellings must share to be the same name: NFC, casefolded, trimmed."""

    return unicodedata.normalize("NFC", text.strip()).casefold()


def _clean(text: str) -> str:
    return unicodedata.normalize("NFC", text.strip())


def _ends_with(text: str, ending: str) -> bool:
    """``text`` ends in ``ending``, case-insensitively (both NFC)."""

    if not ending:
        return True
    return len(text) >= len(ending) and name_key(text[-len(ending) :]) == name_key(ending)


def _styled(source: str, built: str) -> str:
    """``built`` in ``source``'s capitalisation: all capitals, a capital first, or none."""

    letters = [char for char in source if char.isalpha()]
    if len(letters) > 1 and all(char.isupper() for char in letters):
        return built.upper()
    if letters and letters[0].isupper():
        return built[:1].upper() + built[1:]
    if letters and all(char.islower() for char in letters):
        return built.lower()
    return built


def _same_script(text: str, form: str) -> bool:
    """An ending rule applies to a name in its own script: a Cyrillic default ending
    never turns Mykola into "Mykolaович"."""

    return script([text]) == script([form])


def _replace_ending(source: str, ending: str, replacement: str) -> str:
    stem = source[: len(source) - len(ending)] if ending else source
    return _styled(source, stem + replacement.lower())


@dataclass(frozen=True)
class PatronymicResult:
    forms: Forms
    rule: PatronymicRule


def patronymic(rules: Iterable[PatronymicRule], father: str | None) -> PatronymicResult | None:
    """A son's and a daughter's patronymic from the father's given name, and the rule."""

    if not father or not father.strip():
        return None
    given = _clean(father)
    key = name_key(given)
    rules = list(rules)
    for rule in rules:
        if rule.kind == "exact" and name_key(rule.name) == key:
            return PatronymicResult(
                Forms(
                    _styled(given, _clean(rule.son).lower()),
                    _styled(given, _clean(rule.daughter).lower()),
                ),
                rule,
            )
    endings = [
        rule
        for rule in rules
        if rule.kind == "ending"
        and _ends_with(given, _clean(rule.name))
        and _same_script(given, _clean(rule.son))
        # A name is never all ending: "о" alone is not a name.
        and len(_clean(rule.name)) < len(given)
    ]
    if not endings:
        return None
    rule = max(endings, key=lambda item: len(_clean(item.name)))
    ending = _clean(rule.name)
    return PatronymicResult(
        Forms(
            _replace_ending(given, ending, _clean(rule.son)),
            _replace_ending(given, ending, _clean(rule.daughter)),
        ),
        rule,
    )


@dataclass(frozen=True)
class SurnameResult:
    forms: Forms
    rule: SurnameRule | None


def feminine(rules: Iterable[SurnameRule], surname: str) -> SurnameResult:
    """A masculine surname and its feminine form; with no matching rule it keeps its form."""

    text = _clean(surname)
    found = [
        rule
        for rule in rules
        if _clean(rule.masculine)
        and _ends_with(text, _clean(rule.masculine))
        and _same_script(text, _clean(rule.feminine))
        and len(_clean(rule.masculine)) < len(text)
    ]
    if not found:
        return SurnameResult(Forms(text, text), None)
    rule = max(found, key=lambda item: len(_clean(item.masculine)))
    return SurnameResult(
        Forms(text, _replace_ending(text, _clean(rule.masculine), _clean(rule.feminine))), rule
    )


def _pick(candidates: list[str], known: set[str]) -> str | None:
    """The one candidate left: alone, or alone among the names the workspace knows."""

    distinct: dict[str, str] = {}
    for candidate in candidates:
        distinct.setdefault(name_key(candidate), candidate)
    if len(distinct) == 1:
        return next(iter(distinct.values()))
    among = [value for key, value in distinct.items() if key in known]
    return among[0] if len(among) == 1 else None


def father_candidates(rules: Iterable[PatronymicRule], patronymic_text: str) -> list[str]:
    """Every given name whose patronymic is ``patronymic_text`` by the rules: the exact
    rows, else the names through the longest matching ending. Each one gives the
    patronymic back (a name a more specific rule would treat otherwise is left out)."""

    text = _clean(patronymic_text)
    if not text:
        return []
    key = name_key(text)
    rules = list(rules)
    exact = [
        _styled(text, _clean(rule.name).lower())
        for rule in rules
        if rule.kind == "exact" and key in (name_key(rule.son), name_key(rule.daughter))
    ]
    if exact:
        return exact
    found: list[tuple[int, str]] = []
    for rule in rules:
        if rule.kind != "ending":
            continue
        for form in (_clean(rule.son), _clean(rule.daughter)):
            if form and _ends_with(text, form) and len(form) < len(text):
                found.append((len(form), _replace_ending(text, form, _clean(rule.name))))
    if not found:
        return []
    longest = max(length for length, _ in found)
    names = [name for length, name in found if length == longest]
    # Only names the rules would turn back into this patronymic.
    back = []
    for name in names:
        result = patronymic(rules, name)
        if result and key in (name_key(result.forms.male), name_key(result.forms.female)):
            back.append(name)
    return back


def father_given(
    rules: Iterable[PatronymicRule], patronymic_text: str, known: set[str]
) -> str | None:
    """The father's given name from a child's patronymic, or None when it stays ambiguous.
    ``known``: the name keys of the workspace's men, which settle a tie (Петрович: Петро or
    Петр)."""

    return _pick(father_candidates(rules, patronymic_text), known)


def masculine_candidates(rules: Iterable[SurnameRule], surname: str) -> list[str]:
    """Every masculine surname whose feminine form is ``surname``: through the longest
    matching feminine ending. A one-letter ending also fits a surname that is the same for
    both sexes (Сковорода), so the surname as it is joins them; with no rule it keeps its form."""

    text = _clean(surname)
    if not text:
        return []
    rules = list(rules)
    found = [
        rule
        for rule in rules
        if _clean(rule.feminine)
        and _ends_with(text, _clean(rule.feminine))
        and len(_clean(rule.feminine)) < len(text)
    ]
    if not found:
        return [text]
    longest = max(len(_clean(rule.feminine)) for rule in found)
    names = [
        _replace_ending(text, _clean(rule.feminine), _clean(rule.masculine))
        for rule in found
        if len(_clean(rule.feminine)) == longest
    ]
    # Only surnames the rules would turn back into this one.
    names = [
        name for name in names if name_key(feminine(rules, name).forms.female) == name_key(text)
    ]
    if longest <= 1 and name_key(feminine(rules, text).forms.female) == name_key(text):
        names.append(text)
    return names


def masculine(rules: Iterable[SurnameRule], surname: str, known: set[str]) -> str | None:
    """A feminine surname's masculine form, or None when it stays ambiguous. ``known``:
    the surname keys of the workspace's men."""

    return _pick(masculine_candidates(rules, surname), known)


def surname_for(
    rules: Iterable[SurnameRule],
    surname: str | None,
    source_sex: str,
    target_sex: str,
    known: set[str],
) -> str | None:
    """``surname`` (of someone of ``source_sex``) in ``target_sex``'s form."""

    if not surname or not surname.strip():
        return None
    rules = list(rules)
    text = _clean(surname)
    if target_sex == source_sex:
        return text
    if source_sex == "male" and target_sex == "female":
        return feminine(rules, text).forms.female
    if source_sex == "female" and target_sex == "male":
        return masculine(rules, text, known)
    return None


# The grammar of East Slavic patronymics, for a patronymic no rule's form ends it: -ович,
# -евич, -ич, -іч (Фомич, Ілліч) are a son's; -івна, -ївна, -овна, -евна, -ична, -ічна,
# -ишна a daughter's; with the Latin spellings of both. Endings, never names.
_SON_ENDINGS = ("ич", "іч", "ych", "ich")
_DAUGHTER_ENDINGS = ("вна", "ична", "ічна", "ишна", "vna", "chna", "shna")


def sex_from_patronymic(rules: Iterable[PatronymicRule], patronymic_text: str | None) -> str | None:
    """The sex a patronymic says ("male" or "female"), or None when it says neither or both.

    The rules' son and daughter forms come first: a form the patronymic is (an exact rule)
    or ends with (an ending rule), the longest one deciding; then the grammar's endings."""

    text = _clean(patronymic_text or "")
    if not text:
        return None
    key = name_key(text)
    found: list[tuple[int, str]] = []
    for rule in rules:
        for form, sex in ((_clean(rule.son), "male"), (_clean(rule.daughter), "female")):
            if not form:
                continue
            if rule.kind == "exact":
                if key == name_key(form):
                    found.append((len(text) + 1, sex))
            elif _ends_with(text, form) and len(form) < len(text):
                found.append((len(form), sex))
    if found:
        longest = max(length for length, _ in found)
        sexes = {sex for length, sex in found if length == longest}
        return sexes.pop() if len(sexes) == 1 else None
    son = any(_ends_with(text, ending) and len(ending) < len(text) for ending in _SON_ENDINGS)
    daughter = any(
        _ends_with(text, ending) and len(ending) < len(text) for ending in _DAUGHTER_ENDINGS
    )
    if son == daughter:
        return None
    return "male" if son else "female"
