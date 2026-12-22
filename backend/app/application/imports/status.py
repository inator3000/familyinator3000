"""Whether an import or undo of the archive is under way: while one is, the archive is
read-only, so every write asks here first."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import errors
from db.models import GedcomImport

ACTIVE = ("queued", "running", "undoing")


def effective_status(job: GedcomImport) -> str:
    """The stored status, except that a job nobody holds or will pick up
    again (its last lease ran out) has failed, or for an undo, not happened."""

    if job.status in ACTIVE and job.available_at is None:
        return "done" if job.job == "undo" else "failed"
    if job.status == "queued" and job.job == "undo":
        return "undoing"
    return job.status


def is_active(job: GedcomImport) -> bool:
    return effective_status(job) in ACTIVE


async def active_job(db: AsyncSession, workspace_id: UUID) -> GedcomImport | None:
    """The archive's import or undo that is active, by the same rule as everywhere
    else (a job whose attempts ran out is not), or None."""

    jobs = (
        await db.execute(
            select(GedcomImport).where(
                GedcomImport.workspace_id == workspace_id, GedcomImport.status.in_(ACTIVE)
            )
        )
    ).scalars()
    return next((job for job in jobs if is_active(job)), None)


async def refuse_while_importing(db: AsyncSession, workspace_id: UUID) -> None:
    """409 while an import or undo of the archive is active: the archive is read-only."""

    job = await active_job(db, workspace_id)
    if job is not None:
        raise errors.archive_read_only(job.job)


__all__ = ["ACTIVE", "active_job", "effective_status", "is_active", "refuse_while_importing"]
