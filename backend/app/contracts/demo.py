from __future__ import annotations

from datetime import datetime

from inator_backend_kit import StrictResponseModel
from pydantic import Field


class DemoCreditOut(StrictResponseModel):
    """Where a part of the demo's data comes from and under which terms."""

    what: str
    label: str
    url: str


class DemoOut(StrictResponseModel):
    """Whether this instance is a public demo (``FAMILY_DEMO=1``), and then
    when its data is next reset, the shared account to sign in with and
    where its data comes from."""

    enabled: bool
    reset_minutes: int | None = None
    next_reset_at: datetime | None = None
    username: str | None = None
    password: str | None = None
    credits: list[DemoCreditOut] = Field(default_factory=list)
