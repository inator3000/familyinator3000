"""The version of a record that has an edit form (``app.application.archive.edits``)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import Field

RecordVersion = Annotated[
    datetime,
    Field(
        description="Moves when something the record's edit form shows changes. Send it back "
        "unchanged as `seen_version` with an edit; compare it for equality only"
    ),
]
SeenVersion = Annotated[
    datetime | None,
    Field(
        description="The `version` the edit was started from. When the record has another one by "
        "now, nothing is saved and the answer is 409 `record_changed`, with who changed it and "
        "when. Without it the edit is saved whatever happened in between",
    ),
]
