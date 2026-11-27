"""``GET /api/search``: the shell's "/" dialog, over the providers of
``app.application.search``. Read like ``GET /people``: every member of the
workspace, an API token with the ``all`` scope."""

from __future__ import annotations

from inator_backend_kit.search import SearchConfig, create_search_router

from app.application.search import registry
from app.transport.dependencies import get_db, get_family_context

router = create_search_router(SearchConfig(registry, context=get_family_context, db=get_db))
