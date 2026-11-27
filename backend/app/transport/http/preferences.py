"""backend-kit's date and time preferences route: ``PATCH /auth/preferences``
changes how the caller's dates and times are written (Settings → Account →
Preferences); ``/auth/me`` carries them (``preferences_me_extra`` in
``app/main.py``).

They are the whole account's, so they take a signed-in session
(``get_jwt_user``), never an API token, which is minted for one workspace."""

from __future__ import annotations

from inator_backend_kit.preferences import PreferencesRouterConfig, create_preferences_router

from app.transport.dependencies import get_db, get_jwt_user
from db.models import UserPreferences

router = create_preferences_router(
    PreferencesRouterConfig(model=UserPreferences, get_db=get_db, get_current_user=get_jwt_user)
)
