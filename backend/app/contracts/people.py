"""Request and response schemas of people, their names and their relatives."""

from __future__ import annotations

from datetime import date as date_type
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from inator_backend_kit import (
    StrictRequestModel,
    StrictResponseModel,
    bounded_collection,
    bounded_string,
    normalize_optional_string,
)
from pydantic import BeforeValidator, Field, ValidationInfo, field_validator

from app.contracts.dates import DateIn, DateOut
from app.contracts.events import PersonEventOut
from app.contracts.media import MediaRefOut, PortraitOut
from app.contracts.place_refs import CITY_RULE, CityOut, PlaceAtOut, PlaceRefOut
from app.contracts.sources import (
    CitationList,
    CitationOut,
    PersonSourceOut,
    ProofState,
)
from app.contracts.versions import RecordVersion, SeenVersion
from app.domain import names as name_rules
from app.domain.people import PHOTO_RULE


class PhotoGap(StrEnum):
    """Research's Photo gap of a living person: no photo, only old ones, only undated ones."""

    NONE = "none"
    OLD = "old"
    UNDATED = "undated"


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
    """How a child belongs to its own parent. A step-parent is not a link: it is a
    parent's partner who is not the child's parent, worked out from the families."""

    BIRTH = "birth"
    ADOPTED = "adopted"
    FOSTER = "foster"
    UNKNOWN = "unknown"


class FamilyKind(StrEnum):
    MARRIED = "married"
    PARTNERS = "partners"
    UNKNOWN = "unknown"


# A family's kind on the tree, the relation names and a person's relatives
# (`app.domain.graph.shown_kind`).
SHOWN_KIND = (
    "The kind it is shown as: `unknown` with a Marriage event, dated or not, reads "
    "`married`; the family's own record keeps the stored kind"
)


class SiblingKind(StrEnum):
    FULL = "full"
    HALF = "half"
    STEP = "step"
    ADOPTIVE = "adoptive"


class LivingReason(StrEnum):
    DEATH_RECORDED = "death_recorded"
    BORN_RECENTLY = "born_recently"
    BORN_OVER_110 = "born_over_110"
    DESCENDANT_BORN = "descendant_born"
    RELATIVE_BORN = "relative_born"
    NO_DATES = "no_dates"


class LivingRelation(StrEnum):
    PARTNER = "partner"
    SIBLING = "sibling"


# The rule in one place for every description that names it.
LIVING_RULE = (
    "Derived from the records unless living_override is set: deceased with any death, burial "
    "or cremation; with a birth date, deceased when born more than 110 years ago; without "
    "one, deceased when a descendant g generations down (1 ≤ g ≤ 7) was born more than "
    "110 − 15·g years ago (child 95, grandchild 80, great-grandchild 65, …) or a partner or "
    "sibling more than 110 years ago; anyone else counts as living. Approximate dates count "
    "at the latest day they can mean."
)


class ResearchList(StrEnum):
    """The Dashboard's research to-do rows that open as a list of people."""

    DUPLICATES = "duplicates"
    BIRTH = "birth"
    DEATH = "death"
    PHOTO = "photo"
    NAMES = "names"
    SEX = "sex"


class PersonSort(StrEnum):
    KIN = "kin"
    NAME = "name"
    BIRTH = "birth"
    UPDATED = "updated"


def _blank_to_none(value: object) -> object:
    return normalize_optional_string(value) if isinstance(value, str) else value


# Names and place texts are one line (a card, a row, the GEDCOM export);
# notes and the biography keep their line breaks.
NamePart = Annotated[
    Annotated[str, bounded_string(max_length=200, single_line=True)] | None,
    BeforeValidator(_blank_to_none),
]
ShortPart = Annotated[
    Annotated[str, bounded_string(max_length=100, single_line=True)] | None,
    BeforeValidator(_blank_to_none),
]
OptionalNote = Annotated[
    Annotated[str, bounded_string(max_length=20_000)] | None, BeforeValidator(_blank_to_none)
]
Biography = Annotated[
    Annotated[str, bounded_string(max_length=200_000)] | None, BeforeValidator(_blank_to_none)
]
PlaceText = Annotated[
    Annotated[str, bounded_string(max_length=500, single_line=True)] | None,
    BeforeValidator(_blank_to_none),
]


CALL_NAME_RULE = (
    "Goes by: one word or a run of consecutive words of given, as written there "
    "(«Woodrow» of «Thomas Woodrow»); short forms use it instead of every given name. "
    "Null: they use all of given"
)


class NameIn(StrictRequestModel):
    """One name. A null ``surname`` is unknown (Paraskeviia); any script."""

    type: NameType = NameType.BIRTH
    given: NamePart = Field(default=None, description="Given names: first and middle")
    call_name: NamePart = Field(default=None, description=CALL_NAME_RULE)
    patronymic: NamePart = None
    surname: NamePart = None
    prefix: ShortPart = None
    suffix: ShortPart = None
    nickname: NamePart = None
    note: OptionalNote = None

    @field_validator("call_name")
    @classmethod
    def _call_name_is_a_given_name(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is None:
            return None
        if not name_rules.call_name_fits(info.data.get("given"), value):
            raise ValueError("must be one or more consecutive words of the given names")
        return " ".join(value.split())


class NameItemIn(NameIn):
    """A name of the whole list: with the ``id`` of a name the person has it
    keeps that id, without one it is new."""

    id: UUID | None = None
    citations: CitationList | None = Field(
        default=None,
        description="The name's whole list of citations (as for an event's); left out: unchanged",
    )

    @field_validator("citations")
    @classmethod
    def _citations_are_not_cleared(cls, value: object) -> object:
        if value is None:
            raise ValueError("cannot be null; send [] to remove every citation")
        return value


class VitalIn(StrictRequestModel):
    """A birth or death recorded with the person, as their preferred event."""

    date: DateIn | None = None
    place_id: UUID | None = Field(default=None, description="The place (GET /api/places)")
    place_text: PlaceText = None


class PersonCreate(StrictRequestModel):
    names: Annotated[list[NameIn], bounded_collection(min_length=1, max_length=50)] = Field(
        description="The first is the primary (displayed) name"
    )
    sex: Sex = Sex.UNKNOWN
    living_override: bool | None = Field(
        default=None,
        description="True living, false deceased; null: derived from the records. " + LIVING_RULE,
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
    living_override: bool | None = Field(
        default=None,
        description="True living, false deceased; null (sent): derived from the records. "
        + LIVING_RULE,
    )
    biography: Biography = None
    seen_version: SeenVersion = None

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
    call_name: str | None = Field(description=CALL_NAME_RULE)
    patronymic: str | None
    surname: str | None
    prefix: str | None
    suffix: str | None
    nickname: str | None
    note: str | None
    script: NameScript
    display: str
    citations: list[CitationOut]
    proof: ProofState = Field(description="confirmed with a citation, else unconfirmed")


class OtherNameOut(StrictResponseModel):
    type: NameType
    script: NameScript
    display: str


class VitalOut(StrictResponseModel):
    event_id: UUID
    date: DateOut | None
    place: PlaceAtOut | None
    place_text: str | None


class PersonSummaryOut(StrictResponseModel):
    """What every list, tree node and relative shows of a person."""

    id: UUID
    display_name: str = Field(description="Primary name: given, patronymic, surname, suffix")
    given: str | None
    call_name: str | None = Field(
        description="The primary name's Goes by; short forms use it before given"
    )
    patronymic: str | None
    surname: str | None
    birth_surname: str = Field(
        description="Surname of the first birth name in the primary's script; 'unknown' if none"
    )
    other_names: list[OtherNameOut]
    display_script: NameScript | None = Field(
        description="Script of the primary name; another name in a different script is the "
        "same name written otherwise. Null without a name"
    )
    sex: Sex
    living: bool = Field(description="living_override when set, else derived. " + LIVING_RULE)
    lifespan: str = Field(description="1921–1998, abt. 1890–1933, b. 1952, abt. 1865–?, no dates")
    birth: VitalOut | None
    death: VitalOut | None
    approx: bool = Field(description="The preferred birth or death date is not exact")
    conflict: bool
    conflicts: list[str] = Field(description="Event types with claims that cannot all be true")
    occupation: str | None
    age: int | None
    age_at_death: int | None
    sourced: bool = Field(
        description="Some citation is on the person, a name, an own or family event, a family "
        "of theirs or their link as a child (the tree's 'no source' dot when false)"
    )
    unsourced_events: int = Field(
        description="Own events (as a principal) and their families' events without a citation"
    )
    unsourced_names: int = Field(description="Names without a citation")
    portrait_url: str | None = Field(
        description="The person's 256 px square portrait; null: show the placeholder"
    )
    updated_at: datetime


class PersonListItemOut(PersonSummaryOut):
    city: CityOut | None = Field(
        description="The tree card's city: " + CITY_RULE + "; null when neither has a place"
    )
    close: bool = Field(description="In the caller's own Close family in this archive")


class PersonPageOut(StrictResponseModel):
    items: list[PersonListItemOut]
    next_cursor: str | None
    has_more: bool
    total: int


class RelatedPersonOut(StrictResponseModel):
    person: PersonSummaryOut
    relation: ChildRelation = Field(description="The child's relation to the parent")
    role_uk: str = Field(
        description="The parent named in Ukrainian (the tree's Relation names = Українська): батько, усиновлювач"
    )


class ParentFamilyOut(StrictResponseModel):
    family_id: UUID
    kind: FamilyKind = Field(description=SHOWN_KIND)
    parents: list[RelatedPersonOut]
    citations: list[CitationOut] = Field(
        description="Evidence for this person's link as a child of the family"
    )


class FamilyChildOut(StrictResponseModel):
    person: PersonSummaryOut
    relation: ChildRelation = Field(description="The child's relation to this person")
    other_relation: ChildRelation | None = Field(
        description="The child's relation to the other partner, if there is one"
    )
    role_uk: str = Field(
        description="The child named in Ukrainian (the tree's Relation names = Українська): донька, усиновлений син"
    )
    position: int
    citations: list[CitationOut] = Field(description="Evidence for the child's link")


class FamilyDateOut(StrictResponseModel):
    event_id: UUID
    date: DateOut | None
    place: PlaceAtOut | None
    place_text: str | None


class PartnerFamilyOut(StrictResponseModel):
    family_id: UUID
    kind: FamilyKind = Field(description=SHOWN_KIND)
    partner: PersonSummaryOut | None
    partner_role_uk: str | None = Field(
        description="The partner named in Ukrainian (the tree's Relation names = Українська): дружина, партнер"
    )
    marriage: FamilyDateOut | None
    divorce: FamilyDateOut | None
    ended: bool = Field(description="A divorce, annulment or separation is recorded")
    children: list[FamilyChildOut]
    stepchildren: list[StepChildOut] = Field(
        description="The partner's children from their other families who are not this "
        "person's children (worked out, not stored)"
    )
    citations: list[CitationOut] = Field(description="Cited for the family itself (GEDCOM FAM)")


class StepChildOut(StrictResponseModel):
    person: PersonSummaryOut
    family_id: UUID = Field(
        description="The partner's family the child belongs to (a family without this person)"
    )
    role_uk: str = Field(
        description="In Ukrainian (the tree's Relation names = Українська): пасинок, падчерка"
    )
    link_uk: str = Field(description="How they are linked, in Ukrainian: син дружини")


class StepParentOut(StrictResponseModel):
    person: PersonSummaryOut = Field(description="The step-parent")
    parent: PersonSummaryOut = Field(description="The person's parent they are a partner of")
    family_id: UUID = Field(description="The family of the parent and the step-parent")
    kind: FamilyKind = Field(description=f"{SHOWN_KIND}: a wife or husband when married")
    ended: bool = Field(description="A divorce, annulment or separation is recorded for it")
    role_uk: str = Field(
        description="In Ukrainian (the tree's Relation names = Українська): вітчим, мачуха"
    )
    link_uk: str = Field(
        description="How they are linked, in Ukrainian: дружина батька, колишній чоловік матері"
    )


class SiblingOut(StrictResponseModel):
    person: PersonSummaryOut
    kind: SiblingKind
    family_id: UUID
    through: list[PersonSummaryOut] = Field(
        description="The shared parent of a half-sibling; the parent's partner of a step-sibling"
    )
    role_uk: str = Field(
        description="The sibling named in Ukrainian (the tree's Relation names = Українська): брат, єдинокровна сестра"
    )


class RelativesOut(StrictResponseModel):
    parents: list[ParentFamilyOut]
    step_parents: list[StepParentOut] = Field(
        description="Partners of the person's parents who are not their parents, from the "
        "families (a step-parent is never a stored link)"
    )
    families: list[PartnerFamilyOut]
    siblings: list[SiblingOut]


class PersonDeletedOut(StrictResponseModel):
    ok: bool


class PersonRefOut(StrictResponseModel):
    id: UUID
    display_name: str


class LivingDerivedOut(StrictResponseModel):
    """What the records say about the person being alive, ignoring
    living_override (what "Auto" means)."""

    living: bool
    reason: LivingReason = Field(
        description="death_recorded: a death, burial or cremation; born_recently / born_over_110: "
        "the own birth within / more than 110 years ago; descendant_born: a descendant g "
        "generations down born more than 110 − 15·g years ago; relative_born: a partner or "
        "sibling born more than 110 years ago; no_dates: nothing shows the person deceased"
    )
    year: int | None = Field(
        description="The birth year the rule used (own, descendant's or relative's; the latest "
        "year an approximate date can mean: abt. 1890 → 1895); for death_recorded the year of "
        "the death if dated"
    )
    relative: PersonRefOut | None = Field(
        description="The descendant (descendant_born) or the partner or sibling (relative_born)"
    )
    relation: LivingRelation | None = Field(description="relative_born only")
    generations: int | None = Field(
        description="descendant_born only: 1 child, 2 grandchild, 3 great-grandchild, …"
    )
    date: str | None = Field(
        description="Display form of the date the reason rests on (the own, descendant's or "
        "relative's preferred birth; the death, burial or cremation): abt. 1890; null when "
        "none (no_dates, an undated death)"
    )


class OldestLineOut(StrictResponseModel):
    """The strongest evidence this person passes to a new ancestor: the
    person (generations 0, own birth) or a descendant g generations down
    (g ≤ 6) whose latest birth day, 15 years earlier per generation, is the
    earliest (ties: the nearer generation). A new parent of this person is
    deceased when ``latest`` is more than 110 − 15·(generations + 1) years
    before today, compared by the day."""

    person: PersonRefOut
    year: int = Field(description="Birth year (the latest year an approximate date can mean)")
    generations: int = Field(description="0 the person, 1 a child, 2 a grandchild, …")
    date: str = Field(description="Display form of that birth date: abt. 1890")
    latest: date_type = Field(description="The last day that birth date can mean (Gregorian)")


class PersonMissingParentsOut(StrictResponseModel):
    """The parents the person's birth family lacks, counted as the tree's
    ``missing_parents`` and the research counters count them."""

    family_id: UUID | None = Field(
        description="The birth family (the first family the person is a birth child of; an "
        "emptied birth slot keeps it one); a new parent by birth goes into it. Null: none, a "
        "new parent makes one"
    )
    missing: int = Field(
        description="How many parents it lacks: 0, 1 or 2 (every partner "
        "fills a slot, whatever their relation to the person)"
    )
    father: bool = Field(
        description="Offer to add a father: a parent is missing, and the one partner there "
        "(if any) is not male"
    )
    mother: bool = Field(
        description="Offer to add a mother: a parent is missing, and the one partner there "
        "(if any) is not female"
    )


class PersonNameSuggestionsOut(StrictResponseModel):
    """What the workspace's name forms give a person who lacks a patronymic or a surname,
    from their birth father, in their sex's form. Shown as a research suggestion; nothing
    is saved until the member saves the name."""

    patronymic: str | None
    surname: str | None


class HintedSex(StrEnum):
    MALE = "male"
    FEMALE = "female"


class SexHintOut(StrictResponseModel):
    """What a person's patronymic says of their sex while it is unknown: by the workspace's
    name forms (a son's or a daughter's form the patronymic is or ends with, the longest
    deciding), else by the patronymic's own ending (-ич, -іч and Latin -ych, -ich, so
    -ович, -евич: male; -вна, -ична, -ічна, -ишна and Latin -vna, -chna, -shna, so -івна,
    -ївна, -овна, -евна: female). Shown as a research suggestion; the sex is never set by
    it."""

    sex: HintedSex
    patronymic: str = Field(description="The patronymic it is read from")


class DuplicateReason(StrEnum):
    YEARS = "years"
    PARENTS = "parents"


class PossibleDuplicateOut(StrictResponseModel):
    """Another record that may be the same person."""

    id: UUID
    display_name: str = Field(description="Their primary name")
    birth_year: int | None = Field(description="The year of their preferred birth")
    reason: DuplicateReason = Field(
        description="years: born at most 2 years apart; parents: the same parents, and no "
        "birth years that say otherwise"
    )


class NotDuplicateIn(StrictRequestModel):
    other: UUID = Field(description="The person this one is not")


class SuggestionKind(StrEnum):
    """Research suggestions, in the order a person's list gives them."""

    CONFLICT = "conflict"
    DUPLICATE = "duplicate"
    SOURCE = "source"
    EVENTS_SOURCE = "events_source"
    NAMES_SOURCE = "names_source"
    BIRTH = "birth"
    DEATH = "death"
    PARENTS = "parents"
    PHOTO = "photo"
    SEX = "sex"
    PATRONYMIC = "patronymic"
    SURNAME = "surname"


class DismissableSuggestion(StrEnum):
    """The suggestions that can be true of a record and still not apply."""

    SEX = "sex"
    PATRONYMIC = "patronymic"
    SURNAME = "surname"


SUGGESTION_RULE = (
    "Next steps for the record, one rule for the person page, the tree's panel, the tree "
    "card's count and the research counters: conflict (one per event type with competing "
    "records), duplicate (one per possible duplicate), source (the preferred birth, each "
    "family's marriage and the death, without a citation and not in conflict), events_source "
    "(the other events without a citation), names_source (names without a citation), birth "
    "(no birth date), death (not living and no death recorded), parents (the birth family "
    "lacks a parent), photo (the Photo gap), sex (unknown), patronymic (none; the name forms "
    "give one from the birth father), surname (none: the name forms' form of the father's, "
    "else asked for as unknown). sex, patronymic and surname answered "
    "POST /people/{id}/not-needed are left out"
)


class SuggestionOut(StrictResponseModel):
    """One research suggestion: what it is about; the words and the action are the
    client's."""

    key: str = Field(
        description="Stable within the person: conflict-<event type>, duplicate-<person id>, "
        "source-<event id>, events-source, names-source, birth, death, parents, photo, sex, "
        "patronymic, surname"
    )
    kind: SuggestionKind
    event_id: UUID | None = Field(
        default=None,
        description="source: the event without a source; birth: the birth recorded without "
        "a date (null: none recorded)",
    )
    event_type: str | None = Field(
        default=None,
        description="conflict: the event type of the competing records; source: birth, "
        "marriage or death",
    )
    count: int | None = Field(
        default=None,
        description="events_source: the other events without a source; names_source: the "
        "names without one",
    )
    duplicate: PossibleDuplicateOut | None = None
    photo: PhotoGap | None = Field(default=None, description="photo: the Photo gap")
    sex_hint: SexHintOut | None = Field(
        default=None, description="sex: what the patronymic tells, if anything"
    )
    name: str | None = Field(
        default=None,
        description="patronymic / surname: the form the name forms give; null for a surname "
        "they have nothing for (asked for as unknown)",
    )
    dismissable: bool = Field(
        default=False,
        description="POST /people/{id}/not-needed can hide it (sex, patronymic, surname)",
    )


class NotNeededIn(StrictRequestModel):
    kind: DismissableSuggestion = Field(description="The suggestion that does not apply")


class PersonOut(PersonSummaryOut):
    """A person's page: names, events, relatives."""

    names: list[NameOut]
    living_override: bool | None = Field(
        description="True living, false deceased, null derived (living_derived). " + LIVING_RULE
    )
    living_derived: LivingDerivedOut
    oldest_line: OldestLineOut | None = Field(
        description="Null when neither the person nor a descendant up to 6 generations down "
        "has a birth date"
    )
    biography: str | None
    events: list[PersonEventOut] = Field(
        description="Own events and those of the person's families, by date"
    )
    relatives: RelativesOut
    missing_parents: PersonMissingParentsOut
    name_suggestions: PersonNameSuggestionsOut
    sex_hint: SexHintOut | None = Field(
        description="Null unless the sex is unknown and the patronymic tells it"
    )
    possible_duplicates: list[PossibleDuplicateOut] = Field(
        description="Other records that may be this person: a name with the same given name "
        "and surname in any script (one Cyrillic-Latin transliteration, case and diacritics "
        "folded), and either a birth at most 2 years apart or the same parents with no birth "
        "years that say otherwise; a pair answered POST /people/{id}/not-duplicate is left out"
    )
    photo: PhotoGap | None = Field(description=PHOTO_RULE)
    suggestions: list[SuggestionOut] = Field(description=SUGGESTION_RULE)
    places: list[PlaceRefOut] = Field(
        description="The places of the person's own events, each once, in order of the first; "
        "a church, cemetery or building counts as the settlement it lies in "
        "(Velyki Sorochyntsi → Lubny → Poltava)"
    )
    citations: list[CitationOut] = Field(description="Cited for the person in general")
    sources: list[PersonSourceOut] = Field(
        description="Every source cited for the person's own facts (the person, names, events "
        "where they are a principal and their families' events, families, their links as a "
        "child), in order of the first fact each supports; a witness or godparent part is left "
        "out, as it is from sourced"
    )
    media: list[MediaRefOut] = Field(description="Its photos and scans, in their order")
    portrait: PortraitOut | None = Field(description="Where the portrait is cut from")
    created_at: datetime
    version: RecordVersion


class MergeRelationChoiceIn(StrictRequestModel):
    family_id: UUID = Field(description="The family of the relation_conflicts row")
    child_id: UUID
    parent_id: UUID
    relation: ChildRelation = Field(description="One of the two claims (relation_conflicts)")


class PersonMergeIn(StrictRequestModel):
    into: UUID = Field(description="The person that stays")
    relations: list[MergeRelationChoiceIn] = Field(
        default_factory=list,
        max_length=1000,
        description="Which claim to keep where the preview's relation_conflicts disagree; "
        "the kept one's where none is given",
    )


class MergePortrait(StrEnum):
    KEPT = "kept"
    TAKEN = "taken"
    NONE = "none"


class MergeText(StrEnum):
    """What a merge does with the text of the two records (a biography, a place's note)."""

    NONE = "none"
    KEPT = "kept"
    TAKEN = "taken"
    JOINED = "joined"


class MergeDroppedOut(StrictResponseModel):
    """An answer of the merged person that is dropped: the one that stays has another."""

    field: Literal["sex", "living", "call_name", "family_kind"]
    kept: str = Field(
        description="sex: a Sex; living: living or deceased; call_name: the Goes by; "
        "family_kind: a FamilyKind"
    )
    other: str = Field(description="What is dropped, in the same words")
    about: str | None = Field(
        description="call_name: the given names; family_kind: the partner's name"
    )


class PersonMergeMovesOut(StrictResponseModel):
    """What passes from the merged person to the one that stays."""

    names: int = Field(description="Names that become other names of the person that stays")
    names_same: int = Field(
        description="Names the person that stays already has: kept once, with both citations"
    )
    events: int = Field(description="Events that move")
    events_same: int = Field(
        description="Events the person that stays already has (type, date, place and "
        "description): kept once, with the citations of both"
    )
    families: int = Field(description="Families the merged person is a partner in that move")
    families_joined: int = Field(
        description="Families of a couple the person that stays already has: they become one, "
        "its children and events joined"
    )
    parents: int = Field(description="Families the merged person is a child of")
    citations: int = Field(description="Citations for the merged person in general")
    media: int = Field(description="Photos and scans that move")
    portrait: MergePortrait = Field(
        description="kept: the person that stays keeps their portrait; taken: they take the "
        "merged person's; none: neither has one"
    )
    biography: MergeText = Field(
        description="joined: the merged person's follows the other's; taken: the person that "
        "stays had none; kept: the merged person had none, or the same one"
    )
    home: int = Field(description="Members whose Home person the merged person was")
    missing_media: int = Field(
        description="Missing files of an import (not uploaded yet) shown with the merged "
        "person, their events or families: an upload attaches them to what stays"
    )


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


class MergeRelationConflictOut(StrictResponseModel):
    """Two families of one couple, joined by the merge, or the two people merged, both
    children of one family, disagree on how a child belongs to one of the couple."""

    family_id: UUID = Field(description="The family that stays")
    child_id: UUID
    child_name: str
    parent_id: UUID
    parent_name: str
    co_parent_name: str | None = Field(description="The parent's partner in that family")
    kept: ChildRelation = Field(description="The claim of the family or person that stays")
    other: ChildRelation = Field(description="The claim of the family or person merged into it")
    chosen: ChildRelation = Field(description="The claim the merge keeps")


class PersonMergeOut(StrictResponseModel):
    person: PersonOut = Field(
        description="The person that stays, after the merge (the preview: as it would be)"
    )
    moves: PersonMergeMovesOut
    relation_conflicts: list[MergeRelationConflictOut] = Field(
        description="Children with two claims on a parent, from two joined families or from the "
        "two people merged: pick with relations"
    )
    dropped: list[MergeDroppedOut] = Field(
        description="Single answers the two disagree on, where only one can stay: the kept "
        "person's, but Married for a couple either record calls married"
    )
    warnings: list[FamilyWarningOut] = Field(
        description="Partners the merge makes one another's ancestor (saved all the same)"
    )


# -- Close family ------------------------------------------------------------------


class CloseFamilyIn(StrictRequestModel):
    person_ids: list[UUID] = Field(
        min_length=1,
        max_length=200,
        description="People of this archive to add to the caller's Close family; one already "
        "in it stays once",
    )


class CloseFamilyOut(StrictResponseModel):
    """The caller's own Close family in this archive, by name. Nobody else sees it."""

    items: list[PersonSummaryOut]
    total: int


RemindAhead = Literal[0, 1, 3, 7]


class CloseFamilyArchiveOut(StrictResponseModel):
    """One archive the caller is in, with how many people are in their own Close family there."""

    workspace_id: UUID
    name: str
    total: int = Field(description="People in the caller's own Close family in this archive")


class CloseFamilyNoticesOut(StrictResponseModel):
    """The caller's Close family notices (Settings → Notifications): Remind ahead is the
    account's, for every archive; each archive's Close family is the caller's own there."""

    remind_ahead: RemindAhead = Field(
        description="Days before a date it is told again besides its day; 0 is Off (the default)"
    )
    archives: list[CloseFamilyArchiveOut] = Field(
        description="Every archive the caller is in, by name, with their own Close family's size"
    )


class CloseFamilyNoticesIn(StrictRequestModel):
    remind_ahead: RemindAhead = Field(description="0 (Off), 1, 3 or 7 days")


class CloseSuggestionOut(StrictResponseModel):
    person: PersonSummaryOut
    relation: str = Field(description="Who they are to the Home person: mother, brother, grandson")


class CloseSuggestionsOut(StrictResponseModel):
    """The Home person's parents, partners, children, siblings, grandparents and grandchildren
    who are not in the caller's Close family yet; nothing is added until the caller says so."""

    home: PersonSummaryOut | None = Field(
        description="The caller's Home person; null (and no items) without one"
    )
    items: list[CloseSuggestionOut]
