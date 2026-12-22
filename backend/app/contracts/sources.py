"""Request and response schemas of repositories, sources and citations.

GEDCOM: a repository is a REPO, a source a SOUR (TITL, AUTH, REPO + CALN,
DATE, NOTE), a citation a ``SOUR @S@`` with PAGE, QUAY and DATA TEXT under
the INDI, NAME, event, FAM or FAMC it supports.
"""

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
from app.contracts.versions import RecordVersion, SeenVersion


class SourceKind(StrEnum):
    CHURCH_RECORD = "church_record"
    CIVIL_RECORD = "civil_record"
    CENSUS = "census"
    MILITARY_RECORD = "military_record"
    LETTER = "letter"
    INTERVIEW = "interview"
    PHOTO = "photo"
    NEWSPAPER = "newspaper"
    BOOK = "book"
    WEBSITE = "website"
    OTHER = "other"


class CitationQuality(StrEnum):
    """GEDCOM QUAY: primary 3, secondary 2, questionable 1, unreliable 0."""

    PRIMARY = "primary"
    SECONDARY = "secondary"
    QUESTIONABLE = "questionable"
    UNRELIABLE = "unreliable"


class ProofState(StrEnum):
    CONFIRMED = "confirmed"
    UNCONFIRMED = "unconfirmed"
    CONFLICTING = "conflicting"


PROOF_RULE = (
    "conflicting: part of a group of claims that cannot all be true (two births of one person "
    "on dates that do not overlap); else confirmed with at least one citation; else unconfirmed."
)


class CitationTargetKind(StrEnum):
    EVENT = "event"
    NAME = "name"
    FAMILY = "family"
    CHILD = "child"
    PERSON = "person"


class SourceSort(StrEnum):
    TITLE = "title"
    RECENTLY_CITED = "recently_cited"
    MOST_CITED = "most_cited"


def _blank_to_none(value: object) -> object:
    return normalize_optional_string(value) if isinstance(value, str) else value


def _text(max_length: int, *, single_line: bool = False):
    return Annotated[
        Annotated[str, bounded_string(max_length=max_length, single_line=single_line)] | None,
        BeforeValidator(_blank_to_none),
    ]


# Titles, names, locators and URLs are one line; an address and the notes
# keep their line breaks.
Title = Annotated[
    str, bounded_string(min_length=1, max_length=500, strip_whitespace=True, single_line=True)
]
RepositoryName = Annotated[
    str, bounded_string(min_length=1, max_length=300, strip_whitespace=True, single_line=True)
]
ShortName = _text(50, single_line=True)
Author = _text(300, single_line=True)
CallNumber = _text(200, single_line=True)
Page = _text(200, single_line=True)
PlaceText = _text(500, single_line=True)
Address = _text(1000)
Url = _text(2000, single_line=True)
LongText = _text(20_000)


# -- repositories ----------------------------------------------------------------


class RepositoryIn(StrictRequestModel):
    name: RepositoryName = Field(description="State Archive of Poltava Oblast")
    short_name: ShortName = Field(default=None, description="DAPO")
    address: Address = None
    url: Url = None
    note: LongText = None


class RepositoryPatch(StrictRequestModel):
    """Only the fields sent change."""

    name: RepositoryName | None = None
    short_name: ShortName = None
    address: Address = None
    url: Url = None
    note: LongText = None
    seen_version: SeenVersion = None

    @field_validator("name")
    @classmethod
    def _name_is_not_cleared(cls, value: object) -> object:
        if value is None:
            raise ValueError("cannot be null")
        return value


class RepositoryRefOut(StrictResponseModel):
    id: UUID
    name: str
    short_name: str | None


class RepositoryOut(RepositoryRefOut):
    address: str | None
    url: str | None
    note: str | None
    sources: int = Field(description="Sources kept here")
    created_at: datetime
    version: RecordVersion
    updated_at: datetime


class RepositoryListOut(StrictResponseModel):
    items: list[RepositoryOut] = Field(description="By name")


class RepositoryDeletedOut(StrictResponseModel):
    ok: bool
    sources_detached: int = Field(description="Sources that were kept here and now have none")


# -- sources ---------------------------------------------------------------------


class _SourceFields(StrictRequestModel):
    kind: SourceKind = SourceKind.OTHER
    author: Author = None
    repository_id: UUID | None = Field(
        default=None, description="An existing repository; or ``repository`` to make one"
    )
    repository: RepositoryIn | None = Field(
        default=None, description="A new repository made with the source"
    )
    call_number: CallNumber = Field(default=None, description="f. 1011, op. 1, spr. 2133")
    date: DateIn | None = Field(
        default=None, description="The source's own date: 1921, spring 1947"
    )
    place_id: UUID | None = Field(
        default=None, description="Where it was made (GET /api/places); null clears it"
    )
    place_text: PlaceText = None
    url: Url = None
    note: LongText = None

    @model_validator(mode="after")
    def _one_repository(self) -> Self:
        if self.repository_id is not None and self.repository is not None:
            raise ValueError("send at most one of repository_id and repository")
        return self


class SourceCreate(_SourceFields):
    title: Title = Field(description="Metric book, Transfiguration Church, Velyki Sorochyntsi")


class SourcePatch(_SourceFields):
    """Only the fields sent change; ``repository_id`` null detaches it."""

    title: Title | None = None
    kind: SourceKind | None = None  # type: ignore[assignment]
    seen_version: SeenVersion = None

    @field_validator("title", "kind")
    @classmethod
    def _required_fields_are_not_cleared(cls, value: object) -> object:
        if value is None:
            raise ValueError("cannot be null")
        return value


class SourceRefOut(StrictResponseModel):
    """What a citation shows of its source."""

    id: UUID
    number: int
    label: str = Field(description="S1, S2, …: the workspace's own numbering, never reused")
    title: str
    kind: SourceKind
    call_number: str | None
    repository: RepositoryRefOut | None


class SourceSummaryOut(SourceRefOut):
    """A row of the sources list."""

    author: str | None
    date: DateOut | None
    place: PlaceAtOut | None = Field(description="Where it was made, as of its date and today")
    citations: int
    people: int = Field(description="People the citations are about")
    last_cited_at: datetime | None
    updated_at: datetime


class SourcePageOut(StrictResponseModel):
    items: list[SourceSummaryOut]
    next_cursor: str | None
    has_more: bool
    total: int


# -- citations -------------------------------------------------------------------


class _CitationFields(StrictRequestModel):
    page: Page = Field(default=None, description="ark. 45, p. 2 (GEDCOM PAGE)")
    quality: CitationQuality | None = Field(
        default=None, description="GEDCOM QUAY; null: not assessed"
    )
    excerpt: LongText = Field(
        default=None, description="The record's text as transcribed (GEDCOM DATA TEXT)"
    )
    note: LongText = None


class CitationItemIn(_CitationFields):
    """A citation of a fact's whole list: with the ``id`` of one the fact has
    it keeps that id; without one it is new. Exactly one of ``source_id`` and
    ``source`` (a new source made with it)."""

    id: UUID | None = None
    source_id: UUID | None = None
    source: SourceCreate | None = None

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        if (self.source_id is None) == (self.source is None):
            raise ValueError("send exactly one of source_id and source")
        return self


CitationList = Annotated[list[CitationItemIn], bounded_collection(max_length=50)]


class CitationCreate(_CitationFields):
    """Exactly one target: ``event_id``, ``person_name_id``, ``family_id``
    (with ``child_id``: the evidence for that child's link to the family's
    partners) or ``person_id`` (the person in general). Exactly one of
    ``source_id`` and ``source``."""

    source_id: UUID | None = None
    source: SourceCreate | None = None
    event_id: UUID | None = None
    person_name_id: UUID | None = None
    family_id: UUID | None = None
    child_id: UUID | None = None
    person_id: UUID | None = None

    @model_validator(mode="after")
    def _one_target(self) -> Self:
        if (self.source_id is None) == (self.source is None):
            raise ValueError("send exactly one of source_id and source")
        targets = [self.event_id, self.person_name_id, self.family_id, self.person_id]
        if sum(target is not None for target in targets) != 1:
            raise ValueError(
                "name exactly one of event_id, person_name_id, family_id and person_id"
            )
        if self.child_id is not None and self.family_id is None:
            raise ValueError("child_id needs the family_id of the link")
        return self


class CitationPatch(_CitationFields):
    """Only the fields sent change; the target stays."""

    source_id: UUID | None = None

    @field_validator("source_id")
    @classmethod
    def _source_is_not_cleared(cls, value: object) -> object:
        if value is None:
            raise ValueError("cannot be null")
        return value


class CitationTargetOut(StrictResponseModel):
    kind: CitationTargetKind
    event_id: UUID | None
    person_name_id: UUID | None
    family_id: UUID | None
    child_id: UUID | None
    person_id: UUID | None


class CitationOut(StrictResponseModel):
    id: UUID
    source: SourceRefOut
    page: str | None
    quality: CitationQuality | None
    excerpt: str | None
    note: str | None
    target: CitationTargetOut
    created_at: datetime
    updated_at: datetime


class CitationDeletedOut(StrictResponseModel):
    ok: bool


# -- what a source shows ---------------------------------------------------------


class ShownFactOut(StrictResponseModel):
    citation: CitationOut
    label: str = Field(
        description="What it supports: 'Birth · 14 May 1921', 'Name · Николай Петровичъ "
        "Коваленко', 'Child of Petro Kovalenko & Kateryna Marchenko', 'Marriage · 12 Oct 1947'"
    )


class ShownPersonOut(StrictResponseModel):
    person_id: UUID
    display_name: str
    lifespan: str
    facts: list[ShownFactOut] = Field(
        description="Events, names, family and child links, the person in general"
    )


class SourceOut(SourceSummaryOut):
    place_text: str | None
    url: str | None
    note: str | None
    shows: list[ShownPersonOut] = Field(
        description="Its citations by person (a family's or family event's under each partner, "
        "a child link's under the child), people by name"
    )
    media: list[MediaRefOut] = Field(description="Its photos and scans, in their order")
    created_at: datetime
    version: RecordVersion


class SourceDeletedOut(StrictResponseModel):
    ok: bool
    citations_deleted: int


# -- on a person's page ----------------------------------------------------------


class PersonSourceOut(StrictResponseModel):
    """A source cited for this person, with what it supports."""

    source: SourceRefOut
    supports: list[str] = Field(description="Labels of the facts it supports, by date")
    citations: int
