from __future__ import annotations

from fastapi import APIRouter, Depends
from inator_backend_kit.context import OperationContext

from app.application.archive.presenters import date_out
from app.contracts.dates import DateIn, DateOut
from app.transport.dependencies import get_member_context

router = APIRouter(tags=["dates"])


@router.post("/dates/preview", response_model=DateOut)
async def preview_date(
    payload: DateIn,
    _workspace: OperationContext = Depends(get_member_context),
):
    """How a date reads once saved: the same parser and normal forms as event
    dates (``{"text": "ABT @#DJULIAN@ 21 Feb 1894"}`` → ``abt. 21 Feb 1894
    O.S.``). A date that cannot be read is the same 422 an event's date gets.
    Nothing is stored; any member, viewers too."""

    return date_out(payload.value())
