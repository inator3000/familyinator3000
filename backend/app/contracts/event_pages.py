"""The event page's schema: an event with the people of the families taking part."""

from __future__ import annotations

from uuid import UUID

from inator_backend_kit import StrictResponseModel
from pydantic import Field

from app.contracts.events import EventOut
from app.contracts.people import PersonSummaryOut


class EventPageFamilyOut(StrictResponseModel):
    id: UUID
    partners: list[PersonSummaryOut] = Field(description="Its partners, partner 1 first")


class EventPageOut(EventOut):
    """An event as its own page shows it: a family's participant names the family, so the
    page also gets the partners it links to."""

    families: list[EventPageFamilyOut] = Field(
        description="Each family taking part, in the participants' order"
    )
