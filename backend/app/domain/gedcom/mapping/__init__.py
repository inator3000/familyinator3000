"""A parsed GEDCOM file as the archive's records, before anything is stored.

Every INDI, FAM, SOUR, REPO and OBJE becomes a plain record here; NOTE and
SNOTE records are inlined where they are pointed to. What the archive has
no column for is never dropped: the line and everything under it stays on
its record as raw GEDCOM (``Raw``) with an anchor, and the export writes it
back where it came from. Small facts the export needs to write the record
the way it was written (``CHR`` rather than ``BAPM``, a name ``TYPE`` the
archive calls "other") go into ``orig``.

The mapping counts what it did in ``Report`` (unknown tags, dates kept as
phrases, broken pointers, clamped values) for the import's review screen.

The package: ``records`` (limits, tag tables, the record types), ``base`` (what
every part shares), ``people``, ``families``, ``events``, ``sources``, ``media``,
and ``archive``, which reads the whole file. Importers use the names below.
"""

from app.domain.gedcom.mapping.archive import map_archive
from app.domain.gedcom.mapping.events import role_of
from app.domain.gedcom.mapping.people import display_name, living_guess, single_conflicts
from app.domain.gedcom.mapping.records import (
    ATTRIBUTES,
    CUSTOM_EVENTS,
    FAMILY_CUSTOM_ONLY,
    FAMILY_EVENTS,
    INDIVIDUAL_EVENTS,
    MAX_FILES,
    MAX_MEDIA_REFS,
    MAX_PARTICIPANTS,
    NAME_TYPES,
    NOTE,
    PEDIGREE,
    SOURCE_KINDS,
    SOURCE_KINDS_BY_MEDIUM,
    Archive,
    ChildOf,
    CitationRec,
    EventRec,
    FamilyRec,
    Kept,
    MediaRec,
    MediaRef,
    NameRec,
    PersonRec,
    PlaceRef,
    Raw,
    Report,
    RepositoryRec,
    SourceRec,
    joined_lines,
    raw,
)

__all__ = [
    "ATTRIBUTES",
    "CUSTOM_EVENTS",
    "FAMILY_CUSTOM_ONLY",
    "FAMILY_EVENTS",
    "INDIVIDUAL_EVENTS",
    "MAX_FILES",
    "MAX_MEDIA_REFS",
    "MAX_PARTICIPANTS",
    "NAME_TYPES",
    "NOTE",
    "PEDIGREE",
    "SOURCE_KINDS",
    "SOURCE_KINDS_BY_MEDIUM",
    "Archive",
    "ChildOf",
    "CitationRec",
    "EventRec",
    "FamilyRec",
    "Kept",
    "MediaRec",
    "MediaRef",
    "NameRec",
    "PersonRec",
    "PlaceRef",
    "Raw",
    "Report",
    "RepositoryRec",
    "SourceRec",
    "display_name",
    "joined_lines",
    "living_guess",
    "map_archive",
    "raw",
    "role_of",
    "single_conflicts",
]
