"""Request and response schemas of families (unions) and their children."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from inator_backend_kit import StrictRequestModel, StrictResponseModel, bounded_collection
from pydantic import Field, field_validator, model_validator

from app.contracts.events import EventOut
from app.contracts.media import MediaRefOut
from app.contracts.people import (
    ChildRelation,
    FamilyDateOut,
    FamilyKind,
    OptionalNote,
    PersonCreate,
    PersonSummaryOut,
)
from app.contracts.sources import CitationOut


class ChildIn(StrictRequestModel):
    person_id: UUID
    relation1: ChildRelation = Field(
        default=ChildRelation.BIRTH, description="The child's relation to partner1"
    )
    relation2: ChildRelation = Field(
        default=ChildRelation.BIRTH, description="The child's relation to partner2"
    )


class ChildAdd(ChildIn):
    position: int | None = Field(default=None, ge=0, description="Birth order; last when left out")


class ChildPatch(StrictRequestModel):
    relation1: ChildRelation | None = None
    relation2: ChildRelation | None = None
    position: int | None = Field(default=None, ge=0)

    @field_validator("relation1", "relation2", "position")
    @classmethod
    def _required_fields_are_not_cleared(cls, value: object) -> object:
        if value is None:
            raise ValueError("cannot be null")
        return value


class FamilyCreate(StrictRequestModel):
    """Up to two partners (no gender rules) and the children, in birth order.
    A family with no partners holds children of unknown parents."""

    partner1_id: UUID | None = None
    partner2_id: UUID | None = None
    kind: FamilyKind = FamilyKind.UNKNOWN
    note: OptionalNote = None
    children: Annotated[list[ChildIn], bounded_collection(max_length=100)] = Field(
        default_factory=list
    )


class FamilyPatch(StrictRequestModel):
    """Only the fields sent change; a partner set to null leaves the family."""

    partner1_id: UUID | None = None
    partner2_id: UUID | None = None
    kind: FamilyKind | None = None
    note: OptionalNote = None
    children_relation: ChildRelation | None = Field(
        default=None,
        description="With exactly one partner set: every child's relation to that partner, "
        "changed and checked in the same command (the children are theirs too: a partner "
        "who is not their parent is a separate couple, `relation: partner` on the other "
        "partner)",
    )

    @field_validator("kind", "children_relation")
    @classmethod
    def _required_fields_are_not_cleared(cls, value: object) -> object:
        if value is None:
            raise ValueError("cannot be null")
        return value

    @model_validator(mode="after")
    def _relation_names_one_partner(self) -> Self:
        if "children_relation" in self.model_fields_set:
            linked = [
                name
                for name in ("partner1_id", "partner2_id")
                if name in self.model_fields_set and getattr(self, name) is not None
            ]
            if len(linked) != 1:
                raise ValueError("children_relation needs exactly one partner set in the patch")
        return self


class FamilyMemberOut(StrictResponseModel):
    person: PersonSummaryOut
    relation1: ChildRelation
    relation2: ChildRelation
    position: int
    citations: list[CitationOut] = Field(description="Evidence for the child's link")


class FamilyWarningOut(StrictResponseModel):
    """Something odd the archive keeps all the same (B-P3-2: a warning, never a refusal)."""

    code: Literal["family.partner_is_relative"] = Field(
        description="One partner is the other's ancestor (by birth or a legal link)"
    )
    message: str = Field(
        description="In the member's relation language, e.g. 'X is Y's great-grandfather'"
    )
    family_id: UUID = Field(
        description="The family it is about: this one, or another the change made odd"
    )
    ancestor_id: UUID
    descendant_id: UUID


class FamilyOut(StrictResponseModel):
    id: UUID
    partner1: PersonSummaryOut | None
    partner2: PersonSummaryOut | None
    kind: FamilyKind
    note: str | None
    children: list[FamilyMemberOut]
    marriage: FamilyDateOut | None
    divorce: FamilyDateOut | None
    ended: bool = Field(description="A divorce, annulment or separation is recorded")
    events: list[EventOut]
    citations: list[CitationOut] = Field(description="Cited for the family itself (GEDCOM FAM)")
    media: list[MediaRefOut] = Field(description="Its photos and scans, in their order")
    warnings: list[FamilyWarningOut] = Field(
        description="What is odd about the family, saved all the same"
    )
    created_at: datetime
    updated_at: datetime


class FamilyDeletedOut(StrictResponseModel):
    ok: bool


class ChildRemovedOut(StrictResponseModel):
    ok: bool
    family_deleted: bool = Field(description="The family lost its last member and is gone")


class RelativeKind(StrEnum):
    PARENT = "parent"
    PARTNER = "partner"
    CHILD = "child"
    SIBLING = "sibling"


class RelativeIn(StrictRequestModel):
    """Add a relative in one call: a new ``person`` or an existing
    ``person_id`` (exactly one). parent → the person's birth family (made
    with the person as its child if there is none; 409 when it has two); an
    adoptive or foster parent (``child_relation``) → a family of that
    kind with a free slot, else a new one; partner → a new family
    with both (a step-parent is a partner of the parent: add them there);
    child → ``family_id`` (the person must be its partner), or
    ``other_parent_id`` (a new couple family of the person and them), or
    ``without_partner`` (a new family of the person alone; an existing
    partner-less one is a ``family_id``), else the person's only family, else
    a new single-parent family;
    sibling → the person's birth family (a parentless one is made if there is
    none)."""

    relation: RelativeKind
    person: PersonCreate | None = None
    person_id: UUID | None = None
    family_id: UUID | None = Field(default=None, description="For a child: the family it joins")
    other_parent_id: UUID | None = Field(
        default=None,
        description="For a child: its other parent, who has no family with the person yet; "
        "a new couple family of the two is made with the child in it",
    )
    without_partner: bool = Field(
        default=False,
        description="For a child: a new family of the person alone (join an existing "
        "partner-less family with its family_id)",
    )
    child_relation: ChildRelation = Field(
        default=ChildRelation.BIRTH,
        description="The child's relation to the parent(s) the link creates; never step "
        "(a step-parent is a partner of the child's parent, not a link)",
    )

    @model_validator(mode="after")
    def _one_person(self) -> Self:
        if (self.person is None) == (self.person_id is None):
            raise ValueError("send exactly one of person and person_id")
        chosen = [
            name
            for name, value in (
                ("family_id", self.family_id is not None),
                ("other_parent_id", self.other_parent_id is not None),
                ("without_partner", self.without_partner),
            )
            if value
        ]
        if chosen and self.relation is not RelativeKind.CHILD:
            raise ValueError(f"{chosen[0]} is for adding a child")
        if len(chosen) > 1:
            raise ValueError("send at most one of family_id, other_parent_id and without_partner")
        if self.other_parent_id is not None and self.other_parent_id == self.person_id:
            raise ValueError("the other parent cannot be the child")
        return self


class RelativeOut(StrictResponseModel):
    person: PersonSummaryOut
    family: FamilyOut
