"""What ``GET /workspaces/{id}`` adds to backend-kit's workspace detail."""

from __future__ import annotations

from inator_backend_kit import StrictResponseModel
from inator_backend_kit.workspace_management import WorkspaceDetailOut


class WorkspaceContentsOut(StrictResponseModel):
    """What the archive holds, so Settings → General can say what a delete takes."""

    people: int
    families: int
    places: int
    sources: int
    media: int
    file_bytes: int


class FamilyWorkspaceDetailOut(WorkspaceDetailOut):
    contents: WorkspaceContentsOut
