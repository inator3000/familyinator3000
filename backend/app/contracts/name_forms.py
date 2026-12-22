"""Name forms: the workspace's patronymic and surname rules, what they give for a name,
and the suggestions the add form and the research list read from them."""

from __future__ import annotations

import unicodedata
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID

from inator_backend_kit import StrictRequestModel, StrictResponseModel
from pydantic import AfterValidator, Field, model_validator

from app.contracts.versions import RecordVersion, SeenVersion

NAME_FORM_MAX = 60


def _form_text(value: str) -> str:
    text = unicodedata.normalize("NFC", value.strip())
    # The stored match key (casefolded, which can lengthen ß and the like) must fit too.
    if len(text) > NAME_FORM_MAX or len(text.casefold()) > NAME_FORM_MAX:
        raise ValueError(f"at most {NAME_FORM_MAX} characters")
    if any(char.isspace() or unicodedata.category(char).startswith("C") for char in text):
        raise ValueError("one word: no spaces or control characters")
    return text


def _required(value: str) -> str:
    if not value:
        raise ValueError("cannot be empty")
    return value


# An ending may be empty (the default patronymic ending); a form never is.
Ending = Annotated[str, AfterValidator(_form_text)]
Form = Annotated[str, AfterValidator(_form_text), AfterValidator(_required)]


class PatronymicKind(StrEnum):
    EXACT = "exact"
    ENDING = "ending"


class PatronymicRuleIn(StrictRequestModel):
    """``exact``: the father's given name ``name`` gives ``son`` and ``daughter`` whole
    (Микола → Миколайович / Миколаївна). ``ending``: a name ending in ``name`` has it
    replaced by ``son`` / ``daughter`` (ій → ійович / іївна); the empty ending is the
    default for any other name."""

    kind: PatronymicKind
    name: Ending
    son: Form
    daughter: Form

    @model_validator(mode="after")
    def _exact_has_a_name(self) -> Self:
        if self.kind is PatronymicKind.EXACT and not self.name:
            raise ValueError("an exact rule needs the father's name")
        return self


class PatronymicRulePatch(StrictRequestModel):
    kind: PatronymicKind | None = None
    name: Ending | None = None
    son: Form | None = None
    daughter: Form | None = None
    seen_version: SeenVersion = None


class PatronymicRuleOut(StrictResponseModel):
    id: UUID
    kind: PatronymicKind
    name: str
    son: str
    daughter: str
    updated_at: datetime
    version: RecordVersion


class SurnameRuleIn(StrictRequestModel):
    """A masculine ending and the feminine ending that replaces it (ський ↔ ська). A
    surname that no rule matches keeps its form for both sexes."""

    masculine: Form
    feminine: Form


class SurnameRulePatch(StrictRequestModel):
    masculine: Form | None = None
    feminine: Form | None = None
    seen_version: SeenVersion = None


class SurnameRuleOut(StrictResponseModel):
    id: UUID
    masculine: str
    feminine: str
    updated_at: datetime
    version: RecordVersion


class NameFormsOut(StrictResponseModel):
    patronymics: list[PatronymicRuleOut] = Field(
        description="Exact names first, then endings, longest first"
    )
    surnames: list[SurnameRuleOut] = Field(description="Longest masculine ending first")


class NameFormDeletedOut(StrictResponseModel):
    ok: bool


class PatronymicTryOut(StrictResponseModel):
    son: str
    daughter: str
    rule_id: UUID


class SurnameTryOut(StrictResponseModel):
    masculine: str
    feminine: str
    rule_id: UUID | None = Field(description="None: no rule matches, the form stays")


class FatherTryOut(StrictResponseModel):
    given: str | None = Field(description="The one name left, or None while it is ambiguous")
    candidates: list[str] = Field(description="Every name the rules turn into this patronymic")


class NameTryOut(StrictResponseModel):
    """What the rules make of one word: as a father's given name, as a surname (taken as
    masculine, and as feminine) and as a patronymic."""

    patronymic: PatronymicTryOut | None = Field(description="The word as a father's given name")
    surname: SurnameTryOut = Field(description="The word as a masculine surname")
    masculine: FatherTryOut = Field(description="The word as a feminine surname: its masculine")
    father: FatherTryOut = Field(description="The word as a patronymic: the father's given name")


class HintSource(StrEnum):
    FATHER = "father"
    MOTHER = "mother"
    CHILD = "child"
    SIBLING = "sibling"


class HintSex(StrEnum):
    MALE = "male"
    FEMALE = "female"


class NameHintOut(StrictResponseModel):
    value: str
    sex: HintSex | None = Field(description="The new person's sex this form is for; None: any")
    source: HintSource = Field(description="Whose name it comes from")


class NameSuggestionsOut(StrictResponseModel):
    """Chips for the add form: nothing is filled in until the member taps one."""

    given: list[NameHintOut]
    patronymic: list[NameHintOut]
    surname: list[NameHintOut]


class SuggestionRelation(StrEnum):
    PARENT = "parent"
    CHILD = "child"
    SIBLING = "sibling"
    PARTNER = "partner"
