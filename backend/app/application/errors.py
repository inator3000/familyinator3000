"""Familyinator application failures with no HTTP dependency."""

from __future__ import annotations

from uuid import UUID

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
)
CONFLICT_ERRORS = (DUPLICATE_PAIR, FAMILY_FULL, SOURCE_CITED, PLACE_IN_USE)
# Answered 422 like a schema error: the request cannot be saved as sent.
INPUT_ERRORS = (
    NAME_NOT_FOUND,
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


def place_in_use(*, events: int, sources: int, children: int) -> ConflictError:
    return ConflictError(
        PLACE_IN_USE,
        "Events, sources or other places use this place; merge it into another instead",
        params={"events": str(events), "sources": str(sources), "children": str(children)},
    )


def place_cycle(path: str) -> InvalidInputError:
    return InvalidInputError(PLACE_CYCLE, "A place cannot lie inside itself", params={"path": path})


def place_merge_self() -> InvalidInputError:
    return InvalidInputError(
        PLACE_MERGE_SELF, "A place cannot be merged into itself", params={"path": "into"}
    )
