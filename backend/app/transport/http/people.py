from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from inator_backend_kit.context import OperationContext
from inator_backend_kit.dependency_error_responses import cursor_error_responses
from inator_backend_kit.http_error_responses import application_error_responses
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.families import commands as family_commands
from app.application.notices import close_dates
from app.application.people import close as close_family
from app.application.people import commands, queries
from app.contracts.families import RelativeIn, RelativeOut
from app.contracts.people import (
    CloseFamilyIn,
    CloseFamilyNoticesIn,
    CloseFamilyNoticesOut,
    CloseFamilyOut,
    CloseSuggestionsOut,
    NotDuplicateIn,
    NotNeededIn,
    PersonCreate,
    PersonDeletedOut,
    PersonMergeIn,
    PersonMergeOut,
    PersonOut,
    PersonPageOut,
    PersonPatch,
    PersonSort,
    ResearchList,
    Sex,
)
from app.infrastructure.file_store import get_file_store
from app.ports.files import FileStore
from app.transport.dependencies import (
    get_db,
    get_family_context,
    get_jwt_user,
    get_member_context,
    mutation_uow_factory,
)
from app.transport.http_errors import APPLICATION_ERROR_CATALOG
from db.models import User

router = APIRouter(tags=["people"])

GRAPH_ERRORS = (
    errors.CYCLE,
    errors.BIRTH_PARENTS,
    errors.CHILD_IS_PARTNER,
    errors.SAME_PARTNER,
    errors.DUPLICATE_CHILD,
)


def _errors(*codes: str) -> dict:
    return application_error_responses(APPLICATION_ERROR_CATALOG, *codes)


@router.get("/people", response_model=PersonPageOut, responses=cursor_error_responses())
async def list_people(
    q: str | None = Query(
        default=None,
        max_length=200,
        description=(
            "Words found in one name (given, patronymic, surname, nickname), any case, "
            "accents and script: 'Kovalenko' finds 'Коваленко'"
        ),
    ),
    living: bool | None = None,
    sex: Sex | None = None,
    conflicts: bool | None = Query(default=None, description="Only people with conflicting claims"),
    missing_parents: bool | None = Query(
        default=None, description="Only people whose birth family lacks a parent"
    ),
    unsourced: bool | None = Query(
        default=None,
        description="Only people with a fact without a source (an own or family event, or a "
        "name, without a citation)",
    ),
    close: bool | None = Query(
        default=None,
        description="Only the people in the caller's own Close family (false: only those not "
        "in it)",
    ),
    research: ResearchList | None = Query(
        default=None,
        description="Only the people one of the Dashboard's research to-do rows counts: a "
        "possible duplicate, no birth date, deceased with no death recorded, no photo or no "
        "recent one, a patronymic or surname to add, an unknown sex. Nobody while the archive "
        "has that research suggestion group off",
    ),
    sort: PersonSort = Query(
        default=PersonSort.NAME,
        description=(
            "kin: the caller's Home person first, then their partners and blood relatives "
            "(half-siblings too) by the length of the line, then everyone joined only through "
            "a marriage (in-laws, step relatives, relatives by marriage) by the steps between "
            "them in the family graph (a step: parents, siblings, partners, children), "
            "unconnected people last, ties by name; without a Home person the same as name. "
            "A next-page cursor of the steps-only order is refused. name: "
            "surname, then given name; birth: oldest first; updated: newest first"
        ),
    ),
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = Query(default=None, max_length=2048),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.list_people(
        q=q,
        living=living,
        sex=sex,
        conflicts=conflicts,
        missing=missing_parents,
        unsourced=unsourced,
        close=close,
        research=research,
        sort=sort,
        limit=limit,
        cursor=cursor,
        workspace=workspace,
        db=db,
    )


@router.post(
    "/people",
    response_model=PersonOut,
    status_code=201,
    responses=_errors(errors.PLACE_NOT_FOUND),
)
async def create_person(
    payload: PersonCreate,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.create_person(
        payload=payload, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.get(
    "/people/{person_id}", response_model=PersonOut, responses=_errors(errors.PERSON_NOT_FOUND)
)
async def get_person(
    person_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await queries.get_person(person_id=person_id, workspace=workspace, db=db)


@router.patch(
    "/people/{person_id}",
    response_model=PersonOut,
    responses=_errors(
        errors.RECORD_CHANGED,
        errors.PERSON_NOT_FOUND,
        errors.NAME_NOT_FOUND,
        errors.NOT_THIS_FACTS_CITATION,
        errors.SOURCE_NOT_FOUND,
        errors.REPOSITORY_NOT_FOUND,
        errors.PLACE_NOT_FOUND,
    ),
)
async def update_person(
    person_id: UUID,
    payload: PersonPatch,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.update_person(
        person_id=person_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


@router.delete(
    "/people/{person_id}",
    response_model=PersonDeletedOut,
    responses=_errors(errors.PERSON_NOT_FOUND),
)
async def delete_person(
    person_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
):
    """The person's part in every event goes (events left without a
    principal go too), and so do their child links and partner slots;
    families left with nobody are deleted. Their media stay, without the
    links to them; their portrait goes."""

    return await commands.delete_person(
        person_id=person_id,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
        file_store=store,
    )


@router.post(
    "/people/{person_id}/relatives",
    response_model=RelativeOut,
    status_code=201,
    responses=_errors(
        errors.PERSON_NOT_FOUND,
        errors.FAMILY_NOT_FOUND,
        errors.FAMILY_FULL,
        errors.DUPLICATE_PAIR,
        errors.FAMILY_REQUIRED,
        errors.NOT_A_PARTNER,
        errors.PLACE_NOT_FOUND,
        *GRAPH_ERRORS,
    ),
)
async def add_relative(
    person_id: UUID,
    payload: RelativeIn,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """409 ``family.full`` when a parent is added to a birth family that has
    two; 422 ``family.required`` when a child could go into several families."""

    return await family_commands.add_relative(
        person_id=person_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


MERGE_ERRORS = (
    errors.PERSON_NOT_FOUND,
    errors.PERSON_MERGE_SELF,
    errors.PERSON_MERGE_LOOP,
    errors.PERSON_MERGE_COUPLE,
    errors.PERSON_MERGE_PARENTS,
    errors.PERSON_MERGE_RELATION,
    errors.IMPORT_IN_PROGRESS,
)


@router.post(
    "/people/{person_id}/merge-preview",
    response_model=PersonMergeOut,
    responses=_errors(*MERGE_ERRORS),
)
async def preview_person_merge(
    person_id: UUID,
    payload: PersonMergeIn,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
):
    """What merging the person into ``into`` would do, changing nothing: the person that
    stays as they would be (their names, events with any conflicts, relatives) and what
    moves. Refused like the merge itself."""

    return await commands.merge_person(
        person_id=person_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
        file_store=store,
        preview=True,
    )


@router.post(
    "/people/{person_id}/merge",
    response_model=PersonMergeOut,
    responses=_errors(*MERGE_ERRORS),
)
async def merge_person(
    person_id: UUID,
    payload: PersonMergeIn,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
    store: FileStore = Depends(get_file_store),
):
    """Merge the person into ``into``, which stays (its id, primary name and portrait;
    it takes the merged person's portrait only if it has none). The merged person's names
    become its other names (an identical one once); events move, an identical one (type,
    date, place, description) kept once with the citations of both, different ones kept as
    competing claims; their place in families passes to it, and two families of the same
    couple become one (where they disagree on how a child belongs to one of the couple, the
    kept family's claim stands unless ``relations`` picks the other: the preview's
    ``relation_conflicts``; the same for two people who are both children of one family, the
    kept person's claim first); citations, photos, missing files and the Home person follow. The merged person's id then
    reads as the one that stays (``GET /people/{id}``, the tree's focus). Cannot be undone.
    422 ``person.merge_self``, ``person.merge_loop`` (one is the other's ancestor),
    ``person.merge_couple`` (they are partners), ``person.merge_birth_parents`` (more than
    two birth parents: merge the parents first), ``person.merge_relation_choice`` (a choice
    that is not one of a disagreement's claims)."""

    return await commands.merge_person(
        person_id=person_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
        file_store=store,
    )


@router.post(
    "/people/{person_id}/not-duplicate",
    response_model=PersonOut,
    responses=_errors(errors.PERSON_NOT_FOUND),
)
async def not_duplicate(
    person_id: UUID,
    payload: NotDuplicateIn,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Research's "Not a duplicate": the two are different people, and the pair is never
    suggested again on either page. Answers the person's page without it."""

    return await commands.not_duplicate(
        person_id=person_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


@router.post(
    "/people/{person_id}/not-needed",
    response_model=PersonOut,
    responses=_errors(errors.PERSON_NOT_FOUND),
)
async def not_needed(
    person_id: UUID,
    payload: NotNeededIn,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Research's "Not needed" ("Keep unknown" for the sex): the person's suggestion of
    that kind is true and still does not apply, and is never suggested for them again (the
    page, the tree's count, the counters). Answers the person's page without it."""

    return await commands.not_needed(
        person_id=person_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


# -- Close family: the caller's own, per archive ------------------------------------


@router.get("/me/close-family", response_model=CloseFamilyOut)
async def get_close_family(
    workspace: OperationContext = Depends(get_member_context),
    db: AsyncSession = Depends(get_db),
):
    """Your own Close family in this archive, by name; another member's is never shown."""

    return await close_family.list_close(workspace=workspace, db=db)


@router.post(
    "/me/close-family",
    response_model=CloseFamilyOut,
    responses=_errors(errors.PERSON_NOT_FOUND),
)
async def add_close_family(
    payload: CloseFamilyIn,
    workspace: OperationContext = Depends(get_member_context),
    db: AsyncSession = Depends(get_db),
):
    """Add people to your own Close family; viewers keep one too."""

    return await close_family.add_close(
        payload=payload, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.delete(
    "/me/close-family/{person_id}",
    response_model=CloseFamilyOut,
    responses=_errors(errors.PERSON_NOT_FOUND),
)
async def remove_close_family(
    person_id: UUID,
    workspace: OperationContext = Depends(get_member_context),
    db: AsyncSession = Depends(get_db),
):
    """Take a person out of your own Close family (nothing else changes)."""

    return await close_family.remove_close(
        person_id=person_id, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.get("/me/close-family/notices", response_model=CloseFamilyNoticesOut)
async def get_close_family_notices(
    user: User = Depends(get_jwt_user),
    db: AsyncSession = Depends(get_db),
):
    """Your Close family notices, for the whole account (Settings → Notifications): Remind
    ahead, and every archive you are in with how many people are in your own Close family
    there. Nobody else's list is counted."""

    return await close_dates.get_notices(user_id=user.id, db=db)


@router.put("/me/close-family/notices", response_model=CloseFamilyNoticesOut)
async def set_close_family_notices(
    payload: CloseFamilyNoticesIn,
    user: User = Depends(get_jwt_user),
    db: AsyncSession = Depends(get_db),
):
    """Set how many days ahead your Close family's dates are told too (0 is Off), in every
    archive you are in."""

    return await close_dates.set_notices(
        payload=payload, user_id=user.id, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.get("/me/close-family/suggestions", response_model=CloseSuggestionsOut)
async def suggest_close_family(
    workspace: OperationContext = Depends(get_member_context),
    db: AsyncSession = Depends(get_db),
):
    """Your Home person's parents, partners, children, siblings, grandparents and
    grandchildren not in your Close family yet. Nothing is added until you add them."""

    return await close_family.suggest_close(workspace=workspace, db=db)
