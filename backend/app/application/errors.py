"""Familyinator application failures with no HTTP dependency."""

from __future__ import annotations

from uuid import UUID

from inator_backend_kit.edit_conflicts import RECORD_CHANGED
from inator_backend_kit.errors import ConflictError, InvalidInputError, NotFoundError

PERSON_NOT_FOUND = "person.not_found"
FAMILY_NOT_FOUND = "family.not_found"
CHILD_NOT_FOUND = "family.child_not_found"
EVENT_NOT_FOUND = "event.not_found"
NAME_NOT_FOUND = "person.name_not_found"
PERSON_NAME_NOT_FOUND = "person_name.not_found"
REPOSITORY_NOT_FOUND = "repository.not_found"
SOURCE_NOT_FOUND = "source.not_found"
CITATION_NOT_FOUND = "citation.not_found"
SOURCE_CITED = "source.cited"
NOT_THIS_FACTS_CITATION = "citation.not_on_fact"
DUPLICATE_PAIR = "family.duplicate_pair"
FAMILY_FULL = "family.full"
# Graph rules: each names the offending input as ``params.path``.
CYCLE = "family.cycle"
BIRTH_PARENTS = "family.too_many_birth_parents"
CHILD_IS_PARTNER = "family.child_is_partner"
SAME_PARTNER = "family.same_partner"
DUPLICATE_CHILD = "family.duplicate_child"
FAMILY_EMPTY = "family.empty"
FAMILY_REQUIRED = "family.required"
NOT_A_PARTNER = "family.not_a_partner"
PRINCIPAL_REQUIRED = "event.principal_required"
PRINCIPAL_KIND = "event.principal_kind"
DUPLICATE_PARTICIPANT = "event.duplicate_participant"
NOT_A_PRINCIPAL = "event.not_a_principal"
CUSTOM_TYPE = "event.custom_type"
PLACE_NOT_FOUND = "place.not_found"
PLACE_IN_USE = "place.in_use"
PLACE_CYCLE = "place.cycle"
PLACE_MERGE_SELF = "place.merge_self"
# A person merge the graph cannot take (``params.path`` is ``into``).
PERSON_MERGE_SELF = "person.merge_self"
PERSON_MERGE_LOOP = "person.merge_loop"
PERSON_MERGE_COUPLE = "person.merge_couple"
PERSON_MERGE_PARENTS = "person.merge_birth_parents"
PERSON_MERGE_RELATION = "person.merge_relation_choice"
MEDIA_NOT_FOUND = "media.not_found"
MEDIA_LINK_NOT_FOUND = "media_link.not_found"
MEDIA_FILE_NOT_FOUND = "media.file_not_found"
PORTRAIT_NOT_FOUND = "portrait.not_found"
MEDIA_LIMIT = "media.limit_reached"
MEDIA_LINK_DUPLICATE = "media_link.duplicate"
FILE_MISSING = "file.missing"
FILE_UNSUPPORTED = "file.unsupported_type"
FILE_TOO_LARGE = "file.too_large"
TOO_MANY_FILES = "file.too_many"
NOT_MULTIPART = "file.not_multipart"
PORTRAIT_NOT_LINKED = "portrait.not_linked"
PORTRAIT_NOT_IMAGE = "portrait.not_an_image"
PORTRAIT_NOT_SQUARE = "portrait.not_square"
PORTRAIT_TOO_SMALL = "portrait.too_small"
REGION_NEEDS_IMAGE = "media_link.region_needs_image"
REGION_NEEDS_PERSON = "media_link.region_needs_person"
MEDIA_KIND_MISMATCH = "media.kind_mismatch"
IMPORT_NOT_FOUND = "import.not_found"
IMPORT_IN_PROGRESS = "import.in_progress"
EXPORT_BUSY = "export.busy"
IMPORT_NOT_STARTABLE = "import.not_startable"
IMPORT_NOT_UNDOABLE = "import.not_undoable"
IMPORT_CHANGED = "import.changed"
IMPORT_NOT_RUNNING = "import.not_running"
IMPORT_TOO_LARGE = "import.too_large"
IMPORT_UNREADABLE = "import.unreadable"
IMPORT_RELATION = "import.relation_choice"
MISSING_MEDIA_NOT_FOUND = "missing_media.not_found"
MISSING_MEDIA_NOT_WAITING = "missing_media.not_waiting"
NAME_FORM_NOT_FOUND = "name_form.not_found"
NAME_FORM_DUPLICATE = "name_form.duplicate"
NAME_FORM_EXACT_NEEDS_NAME = "name_form.exact_needs_name"

NOT_FOUND_ERRORS = (
    PERSON_NOT_FOUND,
    FAMILY_NOT_FOUND,
    CHILD_NOT_FOUND,
    EVENT_NOT_FOUND,
    PERSON_NAME_NOT_FOUND,
    REPOSITORY_NOT_FOUND,
    SOURCE_NOT_FOUND,
    CITATION_NOT_FOUND,
    PLACE_NOT_FOUND,
    MEDIA_NOT_FOUND,
    MEDIA_LINK_NOT_FOUND,
    MEDIA_FILE_NOT_FOUND,
    PORTRAIT_NOT_FOUND,
    IMPORT_NOT_FOUND,
    MISSING_MEDIA_NOT_FOUND,
    MISSING_MEDIA_NOT_WAITING,
    NAME_FORM_NOT_FOUND,
)
CONFLICT_ERRORS = (
    # A save from a form opened before someone else's save (``seen_version``).
    RECORD_CHANGED,
    IMPORT_IN_PROGRESS,
    EXPORT_BUSY,
    IMPORT_NOT_STARTABLE,
    IMPORT_NOT_UNDOABLE,
    IMPORT_CHANGED,
    IMPORT_NOT_RUNNING,
    DUPLICATE_PAIR,
    FAMILY_FULL,
    SOURCE_CITED,
    PLACE_IN_USE,
    MEDIA_LIMIT,
    MEDIA_LINK_DUPLICATE,
    NAME_FORM_DUPLICATE,
)
# Answered 413: the request body is larger than allowed.
TOO_LARGE_ERRORS = (FILE_TOO_LARGE, TOO_MANY_FILES, IMPORT_TOO_LARGE)
# Answered 415: not a multipart upload.
MEDIA_TYPE_ERRORS = (NOT_MULTIPART,)
# Answered 422 like a schema error: the request cannot be saved as sent.
INPUT_ERRORS = (
    NAME_NOT_FOUND,
    NAME_FORM_EXACT_NEEDS_NAME,
    NOT_THIS_FACTS_CITATION,
    CYCLE,
    BIRTH_PARENTS,
    CHILD_IS_PARTNER,
    SAME_PARTNER,
    DUPLICATE_CHILD,
    FAMILY_EMPTY,
    FAMILY_REQUIRED,
    NOT_A_PARTNER,
    PRINCIPAL_REQUIRED,
    PRINCIPAL_KIND,
    DUPLICATE_PARTICIPANT,
    NOT_A_PRINCIPAL,
    CUSTOM_TYPE,
    PLACE_CYCLE,
    PLACE_MERGE_SELF,
    PERSON_MERGE_SELF,
    PERSON_MERGE_LOOP,
    PERSON_MERGE_COUPLE,
    PERSON_MERGE_PARENTS,
    PERSON_MERGE_RELATION,
    FILE_MISSING,
    FILE_UNSUPPORTED,
    PORTRAIT_NOT_LINKED,
    PORTRAIT_NOT_IMAGE,
    PORTRAIT_NOT_SQUARE,
    PORTRAIT_TOO_SMALL,
    REGION_NEEDS_IMAGE,
    REGION_NEEDS_PERSON,
    MEDIA_KIND_MISMATCH,
    IMPORT_UNREADABLE,
    IMPORT_RELATION,
)


def _path(path: str | None) -> dict:
    return {"path": path} if path else {}


def person_not_found(path: str | None = None) -> NotFoundError:
    # A person of another workspace answers like one that never existed.
    return NotFoundError(PERSON_NOT_FOUND, "Person not found", params=_path(path))


def family_not_found(path: str | None = None) -> NotFoundError:
    return NotFoundError(FAMILY_NOT_FOUND, "Family not found", params=_path(path))


def child_not_found(path: str | None = None) -> NotFoundError:
    return NotFoundError(
        CHILD_NOT_FOUND, "The person is not a child of this family", params=_path(path)
    )


def event_not_found(path: str | None = None) -> NotFoundError:
    return NotFoundError(EVENT_NOT_FOUND, "Event not found", params=_path(path))


def person_name_not_found(path: str | None = None) -> NotFoundError:
    return NotFoundError(PERSON_NAME_NOT_FOUND, "Name not found", params=_path(path))


def name_form_not_found() -> NotFoundError:
    return NotFoundError(NAME_FORM_NOT_FOUND, "Name form rule not found")


def name_form_duplicate(rule_id: UUID | None, path: str) -> ConflictError:
    """``rule_id``: the rule that has the name (unknown when two saves raced)."""

    return ConflictError(
        NAME_FORM_DUPLICATE,
        "A rule for this name or ending already exists",
        params={"path": path, **({"rule_id": str(rule_id)} if rule_id else {})},
    )


def name_form_exact_needs_name() -> InvalidInputError:
    return InvalidInputError(
        NAME_FORM_EXACT_NEEDS_NAME, "An exact rule needs the father's name", params={"path": "name"}
    )


def repository_not_found(path: str | None = None) -> NotFoundError:
    return NotFoundError(REPOSITORY_NOT_FOUND, "Repository not found", params=_path(path))


def source_not_found(path: str | None = None) -> NotFoundError:
    return NotFoundError(SOURCE_NOT_FOUND, "Source not found", params=_path(path))


def citation_not_found() -> NotFoundError:
    return NotFoundError(CITATION_NOT_FOUND, "Citation not found")


def source_cited(count: int) -> ConflictError:
    return ConflictError(
        SOURCE_CITED,
        "The source is cited; delete it with_citations=true to delete its citations too",
        params={"citations": str(count)},
    )


def not_this_facts_citation(path: str) -> InvalidInputError:
    return InvalidInputError(
        NOT_THIS_FACTS_CITATION, "No such citation of this fact", params={"path": path}
    )


def name_not_found(path: str) -> InvalidInputError:
    return InvalidInputError(NAME_NOT_FOUND, "No such name of this person", params={"path": path})


def duplicate_pair(family_id: UUID, path: str | None = None) -> ConflictError:
    return ConflictError(
        DUPLICATE_PAIR,
        "These two people are already partners in another family",
        params={"family_id": str(family_id), **_path(path)},
    )


def family_full(family_id: UUID) -> ConflictError:
    return ConflictError(
        FAMILY_FULL,
        "The person's birth family already has two parents",
        params={"family_id": str(family_id)},
    )


def cycle(path: str) -> InvalidInputError:
    return InvalidInputError(CYCLE, "Nobody can be their own ancestor", params={"path": path})


def too_many_birth_parents(path: str) -> InvalidInputError:
    return InvalidInputError(
        BIRTH_PARENTS, "A person has at most two birth parents", params={"path": path}
    )


def child_is_partner(path: str) -> InvalidInputError:
    return InvalidInputError(
        CHILD_IS_PARTNER,
        "A child of a family cannot be one of its partners",
        params={"path": path},
    )


def same_partner(path: str) -> InvalidInputError:
    return InvalidInputError(
        SAME_PARTNER, "The two partners of a family are two people", params={"path": path}
    )


def duplicate_child(path: str) -> InvalidInputError:
    return InvalidInputError(
        DUPLICATE_CHILD, "The person is already a child of this family", params={"path": path}
    )


def family_empty(path: str | None = None) -> InvalidInputError:
    return InvalidInputError(
        FAMILY_EMPTY,
        "A family needs a partner or a child; delete it instead",
        params=_path(path),
    )


def family_required(family_ids: list[UUID]) -> InvalidInputError:
    return InvalidInputError(
        FAMILY_REQUIRED,
        "The person is a partner in several families: name one in family_id",
        params={"path": "family_id", "family_ids": ",".join(str(fid) for fid in family_ids)},
    )


def not_a_partner(path: str) -> InvalidInputError:
    return InvalidInputError(
        NOT_A_PARTNER, "The person is not a partner of this family", params={"path": path}
    )


def principal_required(path: str = "participants") -> InvalidInputError:
    return InvalidInputError(
        PRINCIPAL_REQUIRED, "An event needs at least one principal", params={"path": path}
    )


def principal_kind(path: str, message: str) -> InvalidInputError:
    return InvalidInputError(PRINCIPAL_KIND, message, params={"path": path})


def duplicate_participant(path: str) -> InvalidInputError:
    return InvalidInputError(
        DUPLICATE_PARTICIPANT, "Each person or family takes part once", params={"path": path}
    )


def not_a_principal(path: str) -> InvalidInputError:
    return InvalidInputError(
        NOT_A_PRINCIPAL, "Not a principal of this event", params={"path": path}
    )


def custom_type(*, required: bool) -> InvalidInputError:
    message = (
        "A custom event needs a custom_type"
        if required
        else "Only a custom event has a custom_type"
    )
    return InvalidInputError(CUSTOM_TYPE, message, params={"path": "custom_type"})


def place_not_found(path: str | None = None) -> NotFoundError:
    return NotFoundError(PLACE_NOT_FOUND, "Place not found", params=_path(path))


def place_in_use(*, events: int, sources: int, children: int, media: int) -> ConflictError:
    return ConflictError(
        PLACE_IN_USE,
        "Events, sources, media or other places use this place; merge it into another instead",
        params={
            "events": str(events),
            "sources": str(sources),
            "children": str(children),
            "media": str(media),
        },
    )


def place_cycle(path: str) -> InvalidInputError:
    return InvalidInputError(PLACE_CYCLE, "A place cannot lie inside itself", params={"path": path})


def place_merge_self() -> InvalidInputError:
    return InvalidInputError(
        PLACE_MERGE_SELF, "A place cannot be merged into itself", params={"path": "into"}
    )


def person_merge_self() -> InvalidInputError:
    return InvalidInputError(
        PERSON_MERGE_SELF, "A person cannot be merged with themself", params={"path": "into"}
    )


def person_merge_loop() -> InvalidInputError:
    return InvalidInputError(
        PERSON_MERGE_LOOP,
        "One of them is the other's ancestor: merged, the person would be their own ancestor",
        params={"path": "into"},
    )


def person_merge_couple() -> InvalidInputError:
    return InvalidInputError(
        PERSON_MERGE_COUPLE,
        "They are partners in a family: merged, the person would be their own partner",
        params={"path": "into"},
    )


def person_merge_relation_choice(index: int) -> InvalidInputError:
    return InvalidInputError(
        PERSON_MERGE_RELATION,
        "Not one of the claims the joined families disagree on: preview the merge again",
        params={"path": f"relations.{index}"},
    )


def person_merge_parents(exits: list[str]) -> InvalidInputError:
    tail = f", or try {' or '.join(exits)}" if exits else ""
    return InvalidInputError(
        PERSON_MERGE_PARENTS,
        "They have different birth parents: merged, the person would have more than two. "
        f"Merge the parents first{tail}",
        params={"path": "into"},
    )


def media_not_found(path: str | None = None) -> NotFoundError:
    return NotFoundError(MEDIA_NOT_FOUND, "Media not found", params=_path(path))


def media_link_not_found(path: str | None = None) -> NotFoundError:
    return NotFoundError(MEDIA_LINK_NOT_FOUND, "Media link not found", params=_path(path))


def media_file_not_found() -> NotFoundError:
    return NotFoundError(MEDIA_FILE_NOT_FOUND, "This media has no such file")


def portrait_not_found() -> NotFoundError:
    return NotFoundError(PORTRAIT_NOT_FOUND, "Portrait not found")


def media_limit(limit: int) -> ConflictError:
    return ConflictError(
        MEDIA_LIMIT,
        "This family archive already has as many media as allowed",
        params={"limit": str(limit)},
    )


def media_link_duplicate(link_id: UUID, path: str) -> ConflictError:
    return ConflictError(
        MEDIA_LINK_DUPLICATE,
        "The media is already linked to this target",
        params={"link_id": str(link_id), "path": path},
    )


def file_missing() -> InvalidInputError:
    return InvalidInputError(
        FILE_MISSING, "Send the files as multipart fields named 'file'", params={"path": "file"}
    )


def unsupported_file(index: int | None = None) -> InvalidInputError:
    return InvalidInputError(
        FILE_UNSUPPORTED,
        "The file is not a photo, scan or document of an accepted type",
        params=_file_path(index),
    )


def file_too_large(max_bytes: int, index: int | None = None) -> InvalidInputError:
    return InvalidInputError(
        FILE_TOO_LARGE,
        "The file is larger than allowed",
        params={"max_bytes": str(max_bytes), **_file_path(index)},
    )


def too_many_files(limit: int) -> InvalidInputError:
    return InvalidInputError(
        TOO_MANY_FILES,
        "Too many files in one upload",
        params={"limit": str(limit), "path": "file"},
    )


def not_multipart() -> InvalidInputError:
    return InvalidInputError(NOT_MULTIPART, "Send the upload as multipart/form-data")


def _file_path(index: int | None) -> dict:
    return {"path": f"file.{index}"} if index is not None else {}


def portrait_not_linked() -> InvalidInputError:
    return InvalidInputError(
        PORTRAIT_NOT_LINKED,
        "A portrait is cut from a photo linked to the person",
        params={"path": "media_id"},
    )


def portrait_not_an_image() -> InvalidInputError:
    return InvalidInputError(
        PORTRAIT_NOT_IMAGE, "A portrait is cut from an image", params={"path": "media_id"}
    )


def portrait_not_square(path: str = "crop") -> InvalidInputError:
    return InvalidInputError(
        PORTRAIT_NOT_SQUARE,
        "The crop is not a square inside the photo",
        params={"path": path},
    )


def region_needs_image(path: str = "region") -> InvalidInputError:
    return InvalidInputError(REGION_NEEDS_IMAGE, "Only an image has regions", params={"path": path})


def region_needs_person() -> InvalidInputError:
    return InvalidInputError(
        REGION_NEEDS_PERSON, "Only a person's link has a region", params={"path": "region"}
    )


def unsupported_kind() -> InvalidInputError:
    return InvalidInputError(
        MEDIA_KIND_MISMATCH,
        "This file cannot be of that kind (a text document is neither a photo nor a scan)",
        params={"path": "kind"},
    )


def portrait_too_small(min_side: int) -> InvalidInputError:
    return InvalidInputError(
        PORTRAIT_TOO_SMALL,
        "The crop is too small for a portrait",
        params={"path": "crop", "min_side": str(min_side)},
    )


def import_not_found() -> NotFoundError:
    return NotFoundError(IMPORT_NOT_FOUND, "Import not found")


def export_busy() -> ConflictError:
    return ConflictError(
        EXPORT_BUSY, "Another export is being written right now; try again in a moment"
    )


def import_in_progress() -> ConflictError:
    return ConflictError(
        IMPORT_IN_PROGRESS, "Another import or undo of this family archive is still running"
    )


def archive_read_only(job: str) -> ConflictError:
    """An archive write while an import or undo runs: the archive is read-only meanwhile."""

    what = "Undo" if job == "undo" else "Import"
    return ConflictError(
        IMPORT_IN_PROGRESS, f"{what} in progress — editing resumes when it finishes"
    )


def import_not_startable(status: str) -> ConflictError:
    return ConflictError(
        IMPORT_NOT_STARTABLE, "Only a previewed import can be started", params={"status": status}
    )


def import_not_undoable(status: str) -> ConflictError:
    return ConflictError(
        IMPORT_NOT_UNDOABLE, "Only a finished import can be undone", params={"status": status}
    )


def import_changed(changed: dict[str, int]) -> ConflictError:
    return ConflictError(
        IMPORT_CHANGED,
        "Records of this import were changed, added to or merged since; remove or merge them "
        "by hand",
        params=changed,
    )


def import_not_running(status: str) -> ConflictError:
    return ConflictError(
        IMPORT_NOT_RUNNING, "Only a running import can be cancelled", params={"status": status}
    )


def import_too_large(max_bytes: int) -> InvalidInputError:
    return InvalidInputError(
        IMPORT_TOO_LARGE, "The file is larger than allowed", params={"max_bytes": str(max_bytes)}
    )


def import_unreadable(reason: str, message: str, line: int | None = None) -> InvalidInputError:
    params = {"reason": reason}
    if line is not None:
        params["line"] = str(line)
    return InvalidInputError(IMPORT_UNREADABLE, message, params=params)


def import_relation_choice(index: int) -> InvalidInputError:
    return InvalidInputError(
        IMPORT_RELATION,
        "Not one of the claims the file's families disagree on: read the preview again",
        params={"path": f"relations.{index}"},
    )


def media_not_waiting() -> NotFoundError:
    return NotFoundError(
        MISSING_MEDIA_NOT_WAITING,
        "No photo with this id waits for a choice: it may have one by now",
    )


def missing_media_not_found() -> NotFoundError:
    return NotFoundError(MISSING_MEDIA_NOT_FOUND, "No missing media entry with this id")
