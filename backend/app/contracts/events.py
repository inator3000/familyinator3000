"""Request and response schemas of events and their participants."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID

from inator_backend_kit import (
    StrictRequestModel,
    StrictResponseModel,
    bounded_collection,
    bounded_string,
    normalize_optional_string,
)
from pydantic import BeforeValidator, Field, field_validator, model_validator

from app.contracts.dates import DateIn, DateOut
from app.contracts.media import MediaRefOut
from app.contracts.place_refs import PlaceAtOut
from app.contracts.sources import PROOF_RULE, CitationList, CitationOut, ProofState
from app.contracts.versions import RecordVersion, SeenVersion


class EventType(StrEnum):
    BIRTH = "birth"
    BAPTISM = "baptism"
    DEATH = "death"
    BURIAL = "burial"
    CREMATION = "cremation"
    RESIDENCE = "residence"
    MOVE = "move"
    OCCUPATION = "occupation"
    EDUCATION = "education"
    MILITARY_SERVICE = "military_service"
    EMIGRATION = "emigration"
    IMMIGRATION = "immigration"
    CENSUS = "census"
    MARRIAGE = "marriage"
    DIVORCE = "divorce"
    ENGAGEMENT = "engagement"
    ANNULMENT = "annulment"
    SEPARATION = "separation"
    CUSTOM = "custom"


class ParticipantRole(StrEnum):
    PRINCIPAL = "principal"
    WITNESS = "witness"
    GODPARENT = "godparent"
    OFFICIANT = "officiant"
    INFORMANT = "informant"
    OTHER = "other"


def _blank_to_none(value: object) -> object:
    return normalize_optional_string(value) if isinstance(value, str) else value


CustomType = Annotated[
    Annotated[
        str,
        bounded_string(min_length=1, max_length=100, strip_whitespace=True, single_line=True),
    ]
    | None,
    BeforeValidator(_blank_to_none),
]
PlaceText = Annotated[
    Annotated[str, bounded_string(max_length=500, single_line=True)] | None,
    BeforeValidator(_blank_to_none),
]
Description = Annotated[
    Annotated[str, bounded_string(max_length=500)] | None, BeforeValidator(_blank_to_none)
]
OptionalNote = Annotated[
    Annotated[str, bounded_string(max_length=20_000)] | None, BeforeValidator(_blank_to_none)
]


class ParticipantIn(StrictRequestModel):
    """A person or a family (exactly one) in a role."""

    person_id: UUID | None = None
    family_id: UUID | None = None
    role: ParticipantRole = ParticipantRole.PRINCIPAL

    @model_validator(mode="after")
    def _one_target(self) -> Self:
        if (self.person_id is None) == (self.family_id is None):
            raise ValueError("name exactly one of person_id and family_id")
        return self


PLACE_TEXT_RULE = "The place as the record wrote it: Сорочинцы Миргородскаго уезда"

Participants = Annotated[list[ParticipantIn], bounded_collection(min_length=1, max_length=50)]


def _check_custom(event_type: EventType | None, custom_type: str | None) -> None:
    if event_type is EventType.CUSTOM and custom_type is None:
        raise ValueError("a custom event needs a custom_type")
    if event_type is not None and event_type is not EventType.CUSTOM and custom_type is not None:
        raise ValueError("only a custom event has a custom_type")


class EventCreate(StrictRequestModel):
    """Individual types take person principals (a shared residence has
    two); marriage, divorce, engagement, annulment and separation one family
    principal; a custom event either. Witnesses, godparents and the other
    roles are people."""

    type: EventType
    custom_type: CustomType = None
    date: DateIn | None = None
    place_id: UUID | None = Field(default=None, description="The place (GET /api/places)")
    place_text: PlaceText = Field(default=None, description=PLACE_TEXT_RULE)
    description: Description = Field(default=None, description="Fitter, Red Army, …")
    note: OptionalNote = None
    participants: Participants
    citations: CitationList = Field(
        default_factory=list, description="Sources cited for the event, made with it"
    )

    @model_validator(mode="after")
    def _custom_type(self) -> Self:
        _check_custom(self.type, self.custom_type)
        return self


class EventPatch(StrictRequestModel):
    """Only the fields sent change; ``participants`` is the whole list."""

    type: EventType | None = None
    custom_type: CustomType = None
    date: DateIn | None = None
    place_id: UUID | None = Field(default=None, description="The place; null clears it")
    place_text: PlaceText = Field(default=None, description=PLACE_TEXT_RULE)
    description: Description = None
    note: OptionalNote = None
    participants: Participants | None = None
    citations: CitationList | None = Field(
        default=None,
        description="The whole list: items with the id of one of the event's citations keep "
        "it, items without one are new, citations left out are deleted",
    )
    seen_version: SeenVersion = None

    @field_validator("type", "participants", "citations")
    @classmethod
    def _required_fields_are_not_cleared(cls, value: object) -> object:
        if value is None:
            raise ValueError("cannot be null")
        return value


class PreferredIn(StrictRequestModel):
    """The principal (exactly one of a person and a family) for whom this
    event becomes the preferred one of its type."""

    person_id: UUID | None = None
    family_id: UUID | None = None

    @model_validator(mode="after")
    def _one_target(self) -> Self:
        if (self.person_id is None) == (self.family_id is None):
            raise ValueError("name exactly one of person_id and family_id")
        return self


class ParticipantOut(StrictResponseModel):
    person_id: UUID | None
    family_id: UUID | None
    role: ParticipantRole
    position: int
    display_name: str = Field(description="The person, or the family's partners")
    preferred: bool = Field(description="Its preferred event of this type (principals only)")
    portrait_url: str | None = Field(
        description="The person's 256 px square portrait; null: a family, or the placeholder"
    )


class EventOut(StrictResponseModel):
    id: UUID
    type: EventType
    custom_type: str | None
    label: str = Field(description="Birth, Military service, or the custom type")
    date: DateOut | None
    place: PlaceAtOut | None = Field(description="The place as of the event's date and today")
    place_text: str | None = Field(description=PLACE_TEXT_RULE)
    description: str | None
    note: str | None
    participants: list[ParticipantOut]
    citations: list[CitationOut]
    proof: ProofState = Field(description=PROOF_RULE)
    media: list[MediaRefOut] = Field(description="Its photos and scans, in their order")
    created_at: datetime
    version: RecordVersion
    updated_at: datetime


class EventFamilyOut(StrictResponseModel):
    id: UUID
    partner_id: UUID | None
    partner_name: str | None


class PersonEventOut(EventOut):
    """An event on a person's page: their own, or one of their families'."""

    role: ParticipantRole = Field(description="The person's role; principal for family events")
    preferred: bool
    family: EventFamilyOut | None = Field(description="Set for an event of a family of the person")


class EventDeletedOut(StrictResponseModel):
    ok: bool
