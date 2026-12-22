"""Request and response schemas of GEDCOM imports."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from inator_backend_kit import StrictRequestModel, StrictResponseModel, bounded_string
from pydantic import Field

from app.contracts.media import LinkTargetKind
from app.contracts.people import ChildRelation
from app.domain.gedcom.encoding import ENCODINGS

Encoding = StrEnum("Encoding", {name.replace("-", "_").upper(): name for name in ENCODINGS})


class ImportStatus(StrEnum):
    # Uploaded and previewed: nothing is written until it is started.
    READY = "ready"
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    # Stopped before the end (``error`` says why); what it wrote can be undone.
    FAILED = "failed"
    # Stopped on request; what it had written is removed, unless someone touched it
    # meanwhile: then it stays (``done`` > 0, ``result["cancel"]["kept"]``) and can be undone.
    CANCELLED = "cancelled"
    UNDOING = "undoing"
    UNDONE = "undone"


class ImportJob(StrEnum):
    IMPORT = "import"
    UNDO = "undo"


class ImportFileOut(StrictResponseModel):
    # The .ged inside a ZIP, or the uploaded file itself.
    gedcom_name: str
    is_zip: bool
    gedcom_bytes: int
    gedcom_version: str | None
    program: str | None
    program_version: str | None
    encoding: str
    encoding_label: str
    # HEAD.CHAR as the file declares it.
    declared_charset: str | None
    # bom, override, declared, detected or default.
    encoding_reason: str
    lines: int


class ImportCountsOut(StrictResponseModel):
    people: int
    families: int
    events: int
    sources: int
    repositories: int
    citations: int
    notes: int
    media_files: int
    media_links: int
    places: int


class ImportMediaOut(StrictResponseModel):
    present: int
    missing: int
    too_large: int
    missing_examples: list[str]
    undecided: int = Field(
        default=0,
        description="Files of the ZIP whose name fits several of the paths: they are stored "
        "without links, and a member says whose they are (``GET /missing-media/undecided``)",
    )


class ImportPlacesOut(StrictResponseModel):
    distinct: int
    # Place names that match a place of the archive all the way up.
    matched: int
    new: int
    places_to_create: int
    matched_examples: list[str]
    new_examples: list[str]


class ExamplesOut(StrictResponseModel):
    count: int
    examples: list[str]


class TagCountOut(StrictResponseModel):
    tag: str
    count: int


class ImportWarningOut(StrictResponseModel):
    code: str
    count: int
    examples: list[str]


class ImportRelationConflictOut(StrictResponseModel):
    """Two FAM records of one couple (merged into one family) disagree on how a child
    belongs to one of the two: the import keeps ``chosen``."""

    child: str = Field(description="The child's xref in the file")
    child_name: str
    parent: str = Field(description="The parent's xref in the file")
    parent_name: str
    claims: list[ChildRelation] = Field(
        description="Every claim the records make, the first record's first", min_length=2
    )
    chosen: ChildRelation = Field(description="The claim kept: the first's unless chosen")


class ImportPreviewOut(StrictResponseModel):
    """What the file holds, measured when it was uploaded (or read again
    in another character set)."""

    file: ImportFileOut
    counts: ImportCountsOut
    media: ImportMediaOut
    places: ImportPlacesOut
    living: ExamplesOut
    duplicates: ExamplesOut
    conflicts: ExamplesOut
    # Lines kept as raw GEDCOM on their records (the export writes them back).
    custom_tags: list[TagCountOut]
    custom_tag_total: int
    patronymics_split: int
    relation_conflicts: list[ImportRelationConflictOut] = Field(default_factory=list)
    warnings: list[ImportWarningOut]
    first_person: str | None
    encodings: list[str]


class ImportOut(StrictResponseModel):
    id: UUID
    status: ImportStatus
    file_name: str
    size_bytes: int
    # The character set chosen over the detected one.
    encoding: str | None
    preview: ImportPreviewOut | None
    # What the run wrote: people, families, events, sources, repositories,
    # citations, media, missing_media, places_created, portraits,
    # first_person_id; ``undo`` once undone.
    result: dict
    done: int
    total: int
    cancel_requested: bool
    error: str | None
    created_at: datetime
    created_by: str | None
    finished_at: datetime | None
    undone_at: datetime | None
    undone_by: str | None
    changed: ImportChangesOut | None = Field(
        description="For a finished import (or a failed one that wrote records): what was "
        "touched since; undo stays while all are 0"
    )


class ImportListOut(StrictResponseModel):
    items: list[ImportOut]


class ImportActivityOut(StrictResponseModel):
    """Whether an import or undo of the archive runs now: the archive is read-only
    meanwhile (every archive write answers 409 ``import.in_progress``)."""

    active: bool
    job: ImportJob | None = Field(description="What runs: an import or the undo of one")
    import_id: UUID | None
    done: int = Field(description="Of an import: how far it got, of ``total``")
    total: int


Xref = Annotated[str, bounded_string(max_length=64, single_line=True)]


class ImportRelationChoiceIn(StrictRequestModel):
    child: Xref = Field(description="The child's xref (``relation_conflicts``)")
    parent: Xref = Field(description="The parent's xref")
    relation: ChildRelation = Field(description="One of the claims")


class ImportStartIn(StrictRequestModel):
    relations: list[ImportRelationChoiceIn] = Field(
        default_factory=list,
        max_length=10_000,
        description="Which claim to keep where the preview's relation_conflicts disagree; "
        "the first's where none is given",
    )


class ImportEncodingIn(StrictRequestModel):
    # None: detect it again.
    encoding: Encoding | None = Field(default=None)


class ImportChangesOut(StrictResponseModel):
    """How many of the import's records were touched since it finished (all 0: untouched,
    it can be undone)."""

    person: int = Field(
        description="Changed, or given a name, event, citation, photo, partner or child by hand"
    )
    family: int = Field(
        description="Changed, or given an event, citation, photo, partner or child by hand"
    )
    event: int
    place: int = Field(description="Changed, or used by a later record or import")
    source: int = Field(description="Changed, or cited or shown by a later record")
    repository: int
    media: int
    merged: int = Field(description="Merges one of its people or families took part in")
    home: int = Field(description="Its people someone has as their Home person")


class UndoCountsOut(StrictResponseModel):
    """What undoing the import deletes, of what still exists; whether it can."""

    available: bool = Field(description="Nothing the import made was touched since")
    reason: str | None = Field(description="import.changed when not available")
    changed: ImportChangesOut
    person: int
    family: int
    event: int
    source: int
    repository: int
    place: int
    media: int
    missing_media: int


class ImportDeletedOut(StrictResponseModel):
    ok: bool


class MissingTargetOut(StrictResponseModel):
    kind: LinkTargetKind
    id: UUID
    label: str = Field(description="Mykola Kovalenko; Marriage · 1947; S1 · Metric book")
    detail: str | None = Field(description="An event's principals")
    person_id: UUID | None = Field(
        description="The person whose page shows it: an event's first principal, "
        "a family's first partner; none for a source"
    )


class MissingMediaOut(StrictResponseModel):
    id: UUID
    import_id: UUID
    path: str = Field(description="The path as the GEDCOM file wrote it")
    title: str | None
    reason: str
    # How many people, events, sources and families it is shown with.
    links: int
    targets: list[MissingTargetOut] = Field(
        description="The people, events, sources and families it is shown with that still exist"
    )


class MissingMediaListOut(StrictResponseModel):
    items: list[MissingMediaOut]
    total: int
    link_total: int = Field(description="The links of every missing file, past the list too")


class MissingMediaDeletedOut(StrictResponseModel):
    deleted: int


class UndecidedPhotoOut(StrictResponseModel):
    id: UUID = Field(description="The media item: a photo of the archive without links")
    name: str = Field(description="What it is matched by: a ``name`` of ``names``")
    title: str
    file_name: str
    content_type: str
    thumbnail_url: str | None
    preview_url: str | None
    file_url: str


class MissingChoiceOut(StrictResponseModel):
    entry_id: UUID
    path: str = Field(description="The path as the GEDCOM file wrote it")
    title: str | None
    targets: list[MissingTargetOut] = Field(
        description="What the file at this path is shown with that still exists"
    )


class MissingNameOut(StrictResponseModel):
    name: str
    total: int = Field(description="Different paths still missing with this name")
    choices: list[MissingChoiceOut] = Field(description="The first 200 of them")


class UndecidedMediaOut(StrictResponseModel):
    """Photos whose name fits missing files with different paths."""

    photos: list[UndecidedPhotoOut] = Field(description="The first 50, oldest first")
    total: int
    names: list[MissingNameOut]


class UndecidedChoiceIn(StrictRequestModel):
    entry_ids: list[UUID] = Field(
        max_length=200,
        description="The missing files it is; none: it stays a photo without links and is no "
        "longer asked about",
    )


class UndecidedChosenOut(StrictResponseModel):
    attached: int = Field(description="Missing files that are this photo now")


class AttachOut(StrictResponseModel):
    # Missing entries that became media with their links.
    attached: int
    # Files that matched no missing entry.
    unmatched: list[str]
    refused: list[str]
    undecided: list[str] = Field(
        description="Files whose name fits missing files with different paths: stored without "
        "links until a member says whose they are (``GET /missing-media/undecided``)"
    )


__all__ = [
    "AttachOut",
    "Encoding",
    "ImportDeletedOut",
    "ImportEncodingIn",
    "ImportListOut",
    "ImportOut",
    "ImportPreviewOut",
    "ImportStatus",
    "MissingMediaDeletedOut",
    "MissingMediaListOut",
    "MissingMediaOut",
    "MissingTargetOut",
    "UndecidedChoiceIn",
    "UndecidedChosenOut",
    "UndecidedMediaOut",
    "UndoCountsOut",
]
