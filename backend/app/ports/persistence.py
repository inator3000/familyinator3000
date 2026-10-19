"""Application-owned transaction boundary protocols."""

from __future__ import annotations

from types import TracebackType
from typing import Protocol, Self


class UnitOfWork(Protocol):
    """Minimal transaction contract used by top-level mutation commands."""

    async def __aenter__(self) -> Self: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...

    async def commit(self) -> None: ...


class UnitOfWorkFactory(Protocol):
    """Create one unit of work over the request's persistence session."""

    def __call__(self) -> UnitOfWork: ...


__all__ = ["UnitOfWork", "UnitOfWorkFactory"]
