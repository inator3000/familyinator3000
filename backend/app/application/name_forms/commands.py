"""Editing the workspace's name-form rules: add, change, remove. A rule's name or ending is
unique per kind (NFC, case-insensitive)."""

from __future__ import annotations

from uuid import UUID

from inator_backend_kit.context import OperationContext
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from app.application.archive import edits, store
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
from db.models import PatronymicRule, SurnameRule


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


async def _check_patronymic(
    db: AsyncSession, workspace_id: UUID, kind: str, key: str, rule_id: UUID | None
) -> None:
    """Refuse a name another rule of the kind has, before anything is written (a pending
    change must not reach the unique index first)."""

    statement = select(PatronymicRule.id).where(
        PatronymicRule.workspace_id == workspace_id,
        PatronymicRule.kind == kind,
        PatronymicRule.name_key == key,
    )
    if rule_id is not None:
        statement = statement.where(PatronymicRule.id != rule_id)
    with db.no_autoflush:
        clash = await db.scalar(statement)
    if clash is not None:
        raise errors.name_form_duplicate(clash, "name")


async def _check_surname(
    db: AsyncSession, workspace_id: UUID, key: str, rule_id: UUID | None
) -> None:
    statement = select(SurnameRule.id).where(
        SurnameRule.workspace_id == workspace_id, SurnameRule.masculine_key == key
    )
    if rule_id is not None:
        statement = statement.where(SurnameRule.id != rule_id)
    with db.no_autoflush:
        clash = await db.scalar(statement)
    if clash is not None:
        raise errors.name_form_duplicate(clash, "masculine")


async def _flush(db: AsyncSession, path: str) -> None:
    """A rule saved at the same moment by someone else is the same refusal."""

    try:
        await db.flush()
    except IntegrityError:
        raise errors.name_form_duplicate(None, path) from None


async def create_patronymic(
    payload: PatronymicRuleIn,
    workspace: OperationContext,
    db: AsyncSession,
    uow_factory: UnitOfWorkFactory,
) -> PatronymicRuleOut:
    async with uow_factory() as uow:
        key = name_key(payload.name)
        await _check_patronymic(db, workspace.workspace_id, payload.kind.value, key, None)
        row = PatronymicRule(
            workspace_id=workspace.workspace_id,
            kind=payload.kind.value,
            name=payload.name,
            name_key=key,
            son=payload.son,
            daughter=payload.daughter,
        )
        db.add(row)
        await _flush(db, "name")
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
        await store.lock_archive(db, workspace.workspace_id)
        row = await _patronymic(db, workspace.workspace_id, rule_id)
        await edits.refuse_if_edited(db, row, payload.seen_version, workspace.actor_id)
        fields = payload.model_dump(exclude_unset=True, exclude_none=True)
        kind = PatronymicKind(fields.get("kind", row.kind)).value
        name = fields.get("name", row.name)
        if kind == PatronymicKind.EXACT.value and not name:
            raise errors.name_form_exact_needs_name()
        await _check_patronymic(db, workspace.workspace_id, kind, name_key(name), row.id)
        row.kind = kind
        row.name = name
        row.name_key = name_key(name)
        row.son = fields.get("son", row.son)
        row.daughter = fields.get("daughter", row.daughter)
        edits.mark_edited(row, workspace.actor_id)
        await _flush(db, "name")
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
        key = name_key(payload.masculine)
        await _check_surname(db, workspace.workspace_id, key, None)
        row = SurnameRule(
            workspace_id=workspace.workspace_id,
            masculine=payload.masculine,
            masculine_key=key,
            feminine=payload.feminine,
        )
        db.add(row)
        await _flush(db, "masculine")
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
        await store.lock_archive(db, workspace.workspace_id)
        row = await _surname(db, workspace.workspace_id, rule_id)
        await edits.refuse_if_edited(db, row, payload.seen_version, workspace.actor_id)
        fields = payload.model_dump(exclude_unset=True, exclude_none=True)
        masculine = fields.get("masculine", row.masculine)
        await _check_surname(db, workspace.workspace_id, name_key(masculine), row.id)
        row.masculine = masculine
        row.masculine_key = name_key(masculine)
        row.feminine = fields.get("feminine", row.feminine)
        edits.mark_edited(row, workspace.actor_id)
        await _flush(db, "masculine")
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
