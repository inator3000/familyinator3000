"""Request and response schemas of people, their names and their relatives."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from inator_backend_kit import (
    StrictRequestModel,
    StrictResponseModel,
    bounded_collection,
    bounded_string,
    normalize_optional_string,
)
from pydantic import BeforeValidator, Field, field_validator

from app.contracts.dates import DateIn, DateOut
from app.contracts.events import PersonEventOut


class Sex(StrEnum):
    MALE = "male"
    FEMALE = "female"
    OTHER = "other"
    UNKNOWN = "unknown"


class NameType(StrEnum):
    BIRTH = "birth"
    MARRIED = "married"
    ALSO_KNOWN_AS = "also_known_as"
    RELIGIOUS = "religious"
    OTHER = "other"


class NameScript(StrEnum):
    LATIN = "latin"
    CYRILLIC = "cyrillic"
    OTHER = "other"


class ChildRelation(StrEnum):
    BIRTH = "birth"
    ADOPTED = "adopted"
    STEP = "step"
    FOSTER = "foster"
    UNKNOWN = "unknown"


class FamilyKind(StrEnum):
    MARRIED = "married"
    PARTNERS = "partners"
    UNKNOWN = "unknown"


class SiblingKind(StrEnum):
    FULL = "full"
    HALF = "half"
    STEP = "step"
    ADOPTIVE = "adoptive"


class PersonSort(StrEnum):
    NAME = "name"
    BIRTH = "birth"
    UPDATED = "updated"


def _blank_to_none(value: object) -> object:
    return normalize_optional_string(value) if isinstance(value, str) else value


NamePart = Annotated[
    Annotated[str, bounded_string(max_length=200)] | None, BeforeValidator(_blank_to_none)
]
ShortPart = Annotated[
    Annotated[str, bounded_string(max_length=100)] | None, BeforeValidator(_blank_to_none)
]
OptionalNote = Annotated[
    Annotated[str, bounded_string(max_length=20_000)] | None, BeforeValidator(_blank_to_none)
]
Biography = Annotated[
    Annotated[str, bounded_string(max_length=200_000)] | None, BeforeValidator(_blank_to_none)
]
PlaceText = Annotated[
    Annotated[str, bounded_string(max_length=500)] | None, BeforeValidator(_blank_to_none)
]


class NameIn(StrictRequestModel):
    """One name. A null ``surname`` is unknown (Paraskeviia); any script."""

    type: NameType = NameType.BIRTH
    given: NamePart = None
    patronymic: NamePart = None
    surname: NamePart = None
    prefix: ShortPart = None
    suffix: ShortPart = None
    nickname: NamePart = None
    note: OptionalNote = None


class NameItemIn(NameIn):
    """A name of the whole list: with the ``id`` of a name the person has it
    keeps that id, without one it is new."""

    id: UUID | None = None


class VitalIn(StrictRequestModel):
    """A birth or death recorded with the person, as their preferred event."""

    date: DateIn | None = None
    place_text: PlaceText = None


class PersonCreate(StrictRequestModel):
    names: Annotated[list[NameIn], bounded_collection(min_length=1, max_length=50)] = Field(
        description="The first is the primary (displayed) name"
    )
    sex: Sex = Sex.UNKNOWN
    living_override: bool | None = Field(
        default=None, description="Null: derived from the records (living unless shown otherwise)"
    )
    biography: Biography = None
    birth: VitalIn | None = None
    death: VitalIn | None = None


class PersonPatch(StrictRequestModel):
    """Only the fields sent change. ``names`` is the whole ordered list: names
    left out are deleted; at least one remains."""

    names: Annotated[list[NameItemIn], bounded_collection(min_length=1, max_length=50)] | None = (
        None
    )
    sex: Sex | None = None
    living_override: bool | None = None
    biography: Biography = None

    @field_validator("names", "sex")
    @classmethod
    def _required_fields_are_not_cleared(cls, value: object) -> object:
        if value is None:
            raise ValueError("cannot be null")
        return value


class NameOut(StrictResponseModel):
    id: UUID
    position: int
    type: NameType
    given: str | None
    patronymic: str | None
    surname: str | None
    prefix: str | None
    suffix: str | None
    nickname: str | None
    note: str | None
    script: NameScript
    display: str


class OtherNameOut(StrictResponseModel):
    type: NameType
    script: NameScript
    display: str


class VitalOut(StrictResponseModel):
    event_id: UUID
    date: DateOut | None
    place_text: str | None


class PersonSummaryOut(StrictResponseModel):
    """What every list, tree node and relative shows of a person."""

    id: UUID
    display_name: str = Field(description="Primary name: given, patronymic, surname")
    given: str | None
    patronymic: str | None
    surname: str | None
    birth_surname: str = Field(
        description="Surname of the first birth name in the primary's script; 'unknown' if none"
    )
    other_names: list[OtherNameOut]
    sex: Sex
    living: bool
    lifespan: str = Field(description="1921–1998, abt. 1890–1933, b. 1952, abt. 1865–?, no dates")
    birth: VitalOut | None
    death: VitalOut | None
    approx: bool = Field(description="The preferred birth or death date is not exact")
    conflict: bool
    conflicts: list[str] = Field(description="Event types with claims that cannot all be true")
    occupation: str | None
    age: int | None
    age_at_death: int | None
    updated_at: datetime


class PersonPageOut(StrictResponseModel):
    items: list[PersonSummaryOut]
    next_cursor: str | None
    has_more: bool
    total: int


class RelatedPersonOut(StrictResponseModel):
    person: PersonSummaryOut
    relation: ChildRelation = Field(description="The child's relation to the parent")


class ParentFamilyOut(StrictResponseModel):
    family_id: UUID
    kind: FamilyKind
    parents: list[RelatedPersonOut]


class FamilyChildOut(StrictResponseModel):
    person: PersonSummaryOut
    relation: ChildRelation = Field(description="The child's relation to this person")
    other_relation: ChildRelation | None = Field(
        description="The child's relation to the other partner, if there is one"
    )
    position: int


class FamilyDateOut(StrictResponseModel):
    event_id: UUID
    date: DateOut | None
    place_text: str | None


class PartnerFamilyOut(StrictResponseModel):
    family_id: UUID
    kind: FamilyKind
    partner: PersonSummaryOut | None
    marriage: FamilyDateOut | None
    divorce: FamilyDateOut | None
    ended: bool = Field(description="A divorce, annulment or separation is recorded")
    children: list[FamilyChildOut]


class SiblingOut(StrictResponseModel):
    person: PersonSummaryOut
    kind: SiblingKind
    family_id: UUID
    through: list[PersonSummaryOut] = Field(
        description="The shared parent of a half-sibling; the parent's partner of a step-sibling"
    )


class RelativesOut(StrictResponseModel):
    parents: list[ParentFamilyOut]
    families: list[PartnerFamilyOut]
    siblings: list[SiblingOut]


class PersonDeletedOut(StrictResponseModel):
    ok: bool


class PersonOut(PersonSummaryOut):
    """A person's page: names, events, relatives."""

    names: list[NameOut]
    living_override: bool | None
    biography: str | None
    events: list[PersonEventOut] = Field(
        description="Own events and those of the person's families, by date"
    )
    relatives: RelativesOut
    created_at: datetime
