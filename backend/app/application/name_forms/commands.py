"""Editing the workspace's name-form rules: add, change, remove. A rule's name or ending is
unique per kind (NFC, case-insensitive)."""

from __future__ import annotations

from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.contracts.name_forms import (
    NameFormDeletedOut,
    PatronymicKind,
    PatronymicRuleIn,
    PatronymicRuleOut,
    PatronymicRulePatch,
    SurnameRuleIn,
    SurnameRuleOut,
    SurnameRulePatch,
)
from app.domain.name_forms import name_key
from app.ports.persistence import UnitOfWorkFactory
from db.models import PatronymicRule, SurnameRule, utc_now


async def _patronymic(db: AsyncSession, workspace_id: UUID, rule_id: UUID) -> PatronymicRule:
    row = await db.scalar(
        select(PatronymicRule).where(
            PatronymicRule.workspace_id == workspace_id, PatronymicRule.id == rule_id
        )
    )
    if row is None:
        raise errors.name_form_not_found()
    return row


async def _surname(db: AsyncSession, workspace_id: UUID, rule_id: UUID) -> SurnameRule:
    row = await db.scalar(
        select(SurnameRule).where(
            SurnameRule.workspace_id == workspace_id, SurnameRule.id == rule_id
        )
    )
    if row is None:
        raise errors.name_form_not_found()
    return row


async def _check_patronymic(db: AsyncSession, row: PatronymicRule) -> None:
    clash = await db.scalar(
        select(PatronymicRule.id).where(
            PatronymicRule.workspace_id == row.workspace_id,
            PatronymicRule.kind == row.kind,
            PatronymicRule.name_key == row.name_key,
            PatronymicRule.id != row.id,
        )
    )
    if clash is not None:
        raise errors.name_form_duplicate(clash, "name")


async def _check_surname(db: AsyncSession, row: SurnameRule) -> None:
    clash = await db.scalar(
        select(SurnameRule.id).where(
            SurnameRule.workspace_id == row.workspace_id,
            SurnameRule.masculine_key == row.masculine_key,
            SurnameRule.id != row.id,
        )
    )
    if clash is not None:
        raise errors.name_form_duplicate(clash, "masculine")


async def create_patronymic(
    payload: PatronymicRuleIn,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> PatronymicRuleOut:
    async with uow_factory() as uow:
        row = PatronymicRule(
            workspace_id=workspace.workspace_id,
            kind=payload.kind.value,
            name=payload.name,
            name_key=name_key(payload.name),
            son=payload.son,
            daughter=payload.daughter,
        )
        await _check_patronymic(db, row)
        db.add(row)
        await db.flush()
        result = PatronymicRuleOut.model_validate(row, from_attributes=True)
        await uow.commit()
        return result


async def update_patronymic(
    rule_id: UUID,
    payload: PatronymicRulePatch,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> PatronymicRuleOut:
    async with uow_factory() as uow:
        row = await _patronymic(db, workspace.workspace_id, rule_id)
        fields = payload.model_dump(exclude_unset=True, exclude_none=True)
        if "kind" in fields:
            row.kind = PatronymicKind(fields["kind"]).value
        if "name" in fields:
            row.name = fields["name"]
            row.name_key = name_key(fields["name"])
        if "son" in fields:
            row.son = fields["son"]
        if "daughter" in fields:
            row.daughter = fields["daughter"]
        if row.kind == PatronymicKind.EXACT.value and not row.name:
            raise errors.name_form_exact_needs_name()
        await _check_patronymic(db, row)
        row.updated_at = utc_now()
        await db.flush()
        result = PatronymicRuleOut.model_validate(row, from_attributes=True)
        await uow.commit()
        return result


async def delete_patronymic(
    rule_id: UUID, workspace: OperationContext, db: AsyncSession, uow_factory: UnitOfWorkFactory
) -> NameFormDeletedOut:
    async with uow_factory() as uow:
        row = await _patronymic(db, workspace.workspace_id, rule_id)
        await db.delete(row)
        await db.flush()
        await uow.commit()
        return NameFormDeletedOut(ok=True)


async def create_surname(
    payload: SurnameRuleIn,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> SurnameRuleOut:
    async with uow_factory() as uow:
        row = SurnameRule(
            workspace_id=workspace.workspace_id,
            masculine=payload.masculine,
            masculine_key=name_key(payload.masculine),
            feminine=payload.feminine,
        )
        await _check_surname(db, row)
        db.add(row)
        await db.flush()
        result = SurnameRuleOut.model_validate(row, from_attributes=True)
        await uow.commit()
        return result


async def update_surname(
    rule_id: UUID,
    payload: SurnameRulePatch,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> SurnameRuleOut:
    async with uow_factory() as uow:
        row = await _surname(db, workspace.workspace_id, rule_id)
        fields = payload.model_dump(exclude_unset=True, exclude_none=True)
        if "masculine" in fields:
            row.masculine = fields["masculine"]
            row.masculine_key = name_key(fields["masculine"])
        if "feminine" in fields:
            row.feminine = fields["feminine"]
        await _check_surname(db, row)
        row.updated_at = utc_now()
        await db.flush()
        result = SurnameRuleOut.model_validate(row, from_attributes=True)
        await uow.commit()
        return result


async def delete_surname(
    rule_id: UUID, workspace: OperationContext, db: AsyncSession, uow_factory: UnitOfWorkFactory
) -> NameFormDeletedOut:
    async with uow_factory() as uow:
        row = await _surname(db, workspace.workspace_id, rule_id)
        await db.delete(row)
        await db.flush()
        await uow.commit()
        return NameFormDeletedOut(ok=True)
