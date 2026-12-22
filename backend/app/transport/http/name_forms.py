from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from inator_backend_kit.context import OperationContext
from inator_backend_kit.http_error_responses import application_error_responses
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.name_forms import commands, queries
from app.contracts.name_forms import (
    NameFormDeletedOut,
    NameFormsOut,
    NameSuggestionsOut,
    NameTryOut,
    PatronymicRuleIn,
    PatronymicRuleOut,
    PatronymicRulePatch,
    SuggestionRelation,
    SurnameRuleIn,
    SurnameRuleOut,
    SurnameRulePatch,
)
from app.transport.dependencies import get_db, get_family_context, mutation_uow_factory
from app.transport.http_errors import APPLICATION_ERROR_CATALOG

router = APIRouter(tags=["name forms"])


def _errors(*codes: str) -> dict:
    return application_error_responses(APPLICATION_ERROR_CATALOG, *codes)


@router.get("/name-forms", response_model=NameFormsOut)
async def list_name_forms(
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """The workspace's patronymic and surname rules; every member reads them."""

    return await queries.list_rules(workspace=workspace, db=db)


@router.get("/name-forms/try", response_model=NameTryOut)
async def try_name_forms(
    name: str = Query(min_length=1, max_length=60),
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """What the rules make of one word, before anyone relies on them."""

    return await queries.try_name(name, workspace=workspace, db=db)


@router.post(
    "/name-forms/patronymics",
    response_model=PatronymicRuleOut,
    status_code=201,
    responses=_errors(errors.NAME_FORM_DUPLICATE),
)
async def create_patronymic_rule(
    payload: PatronymicRuleIn,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.create_patronymic(
        payload=payload, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.patch(
    "/name-forms/patronymics/{rule_id}",
    response_model=PatronymicRuleOut,
    responses=_errors(
        errors.RECORD_CHANGED,
        errors.NAME_FORM_NOT_FOUND,
        errors.NAME_FORM_DUPLICATE,
        errors.NAME_FORM_EXACT_NEEDS_NAME,
    ),
)
async def update_patronymic_rule(
    rule_id: UUID,
    payload: PatronymicRulePatch,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.update_patronymic(
        rule_id=rule_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


@router.delete(
    "/name-forms/patronymics/{rule_id}",
    response_model=NameFormDeletedOut,
    responses=_errors(errors.NAME_FORM_NOT_FOUND),
)
async def delete_patronymic_rule(
    rule_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.delete_patronymic(
        rule_id=rule_id, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.post(
    "/name-forms/surnames",
    response_model=SurnameRuleOut,
    status_code=201,
    responses=_errors(errors.NAME_FORM_DUPLICATE),
)
async def create_surname_rule(
    payload: SurnameRuleIn,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.create_surname(
        payload=payload, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.patch(
    "/name-forms/surnames/{rule_id}",
    response_model=SurnameRuleOut,
    responses=_errors(
        errors.RECORD_CHANGED, errors.NAME_FORM_NOT_FOUND, errors.NAME_FORM_DUPLICATE
    ),
)
async def update_surname_rule(
    rule_id: UUID,
    payload: SurnameRulePatch,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.update_surname(
        rule_id=rule_id,
        payload=payload,
        workspace=workspace,
        db=db,
        uow_factory=mutation_uow_factory(db),
    )


@router.delete(
    "/name-forms/surnames/{rule_id}",
    response_model=NameFormDeletedOut,
    responses=_errors(errors.NAME_FORM_NOT_FOUND),
)
async def delete_surname_rule(
    rule_id: UUID,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    return await commands.delete_surname(
        rule_id=rule_id, workspace=workspace, db=db, uow_factory=mutation_uow_factory(db)
    )


@router.get(
    "/people/{person_id}/name-suggestions",
    response_model=NameSuggestionsOut,
    responses=_errors(errors.PERSON_NOT_FOUND, errors.FAMILY_NOT_FOUND),
)
async def name_suggestions(
    person_id: UUID,
    relation: SuggestionRelation,
    family_id: UUID | None = None,
    other_parent_id: UUID | None = None,
    workspace: OperationContext = Depends(get_family_context),
    db: AsyncSession = Depends(get_db),
):
    """Chips for a new relative's patronymic, surname and (a father's) given name, from the
    workspace's name forms. Nothing is written."""

    return await queries.name_suggestions(
        person_id, relation, family_id, other_parent_id, workspace=workspace, db=db
    )
