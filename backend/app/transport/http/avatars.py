"""backend-kit's account-picture routes: set and remove the caller's picture,
and serve one to an account that may see it (``can_view_avatar``).

They are the whole account's, so they take a signed-in session
(``get_jwt_user``), never an API token, which is minted for one workspace."""

from __future__ import annotations

from inator_backend_kit.avatars import AvatarRouterConfig, create_avatar_router

from app.infrastructure.avatars import can_view_avatar
from app.transport.dependencies import get_db, get_jwt_user
from db.models import UserAvatar

router = create_avatar_router(
    AvatarRouterConfig(
        model=UserAvatar,
        get_db=get_db,
        get_current_user=get_jwt_user,
        can_view=can_view_avatar,
    )
)
