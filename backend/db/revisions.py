"""Which archive changed, counted per workspace, so a whole-archive snapshot can be
kept between requests (audit B-P2-1: People and Dashboard rebuilt every summary of
a 4 000-person archive on each request).

Every write goes through a SQLAlchemy session's ``execute`` or flush: a request's
unit of work, the import worker, a merge. Its flushed rows name their workspace
(``workspace_id``); an ORM bulk ``update``/``delete``/``insert``, or written SQL that
does not start with ``SELECT``, names none, so it counts for every archive. Not
seen, so not to be used for writes: a ``select()`` over a data-modifying CTE, and
``session.connection().execute(...)``. When the transaction commits, each named archive's revision goes up; a
rollback (a merge preview, a refused write) counts nothing. Rows without a
``workspace_id`` (users, sessions, tokens) are not archive data.

The counters live in the process: one process serves the archives (the kit's
starter runs one uvicorn worker, and the import worker runs inside it). A second
process would need the revision in the database instead. ``db.session`` imports this
module to register the hooks; the archive's snapshot reads ``revision``.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import event
from sqlalchemy.orm import ORMExecuteState, Session

_MARKS = "archive_revision_marks"
_READS = ("SELECT", "SHOW", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK")
_every = 0
_archives: dict[UUID, int] = {}


def revision(workspace_id: UUID) -> tuple[int, int]:
    """The archive's revision: what was committed for every archive, and for it."""

    return _every, _archives.get(workspace_id, 0)


def _mark(session: Session, workspace_id: UUID | None) -> None:
    session.info.setdefault(_MARKS, set()).add(workspace_id)


@event.listens_for(Session, "after_flush")
def _flushed(session: Session, _context) -> None:
    for row in (*session.new, *session.dirty, *session.deleted):
        workspace_id = getattr(row, "workspace_id", None)
        if workspace_id is not None:
            _mark(session, workspace_id)


@event.listens_for(Session, "do_orm_execute")
def _executed(state: ORMExecuteState) -> None:
    if state.is_select:
        return
    written = state.is_insert or state.is_update or state.is_delete
    if written or not str(state.statement).lstrip()[:10].upper().startswith(_READS):
        _mark(state.session, None)


@event.listens_for(Session, "after_commit")
def _committed(session: Session) -> None:
    global _every
    marks = session.info.pop(_MARKS, None)
    if not marks:
        return
    if None in marks:
        _every += 1
    for workspace_id in marks - {None}:
        _archives[workspace_id] = _archives.get(workspace_id, 0) + 1


@event.listens_for(Session, "after_rollback")
def _rolled_back(session: Session) -> None:
    session.info.pop(_MARKS, None)


__all__ = ["revision"]
