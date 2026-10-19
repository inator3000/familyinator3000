from __future__ import annotations

from app.application.archive.presenters import date_out
from app.contracts.dates import DateIn, DateOut


async def preview_date(payload: DateIn) -> DateOut:
    """How a date reads once saved, with the same parser and normal forms as
    event dates. Nothing is read or stored."""

    return DateOut.model_validate(date_out(payload.value()))
