from fastapi import APIRouter

from app.transport.http import (
    avatars,
    dates,
    demo,
    events,
    exports,
    families,
    import_uploads,
    imports,
    maps,
    media,
    media_uploads,
    name_forms,
    notifications,
    people,
    places,
    preferences,
    push,
    research,
    search,
    sources,
    timeline,
    tree,
    workspaces,
)

router = APIRouter()
router.include_router(workspaces.router, prefix="/api")
router.include_router(people.router, prefix="/api")
router.include_router(families.router, prefix="/api")
router.include_router(events.router, prefix="/api")
router.include_router(tree.router, prefix="/api")
router.include_router(dates.router, prefix="/api")
router.include_router(sources.router, prefix="/api")
router.include_router(places.router, prefix="/api")
router.include_router(maps.router, prefix="/api")
router.include_router(timeline.router, prefix="/api")
router.include_router(media_uploads.router, prefix="/api")
router.include_router(media.router, prefix="/api")
router.include_router(import_uploads.router, prefix="/api")
router.include_router(imports.router, prefix="/api")
router.include_router(exports.router, prefix="/api")
router.include_router(name_forms.router, prefix="/api")
router.include_router(research.router, prefix="/api")
router.include_router(search.router, prefix="/api")
router.include_router(preferences.router, prefix="/api")
router.include_router(notifications.router, prefix="/api")
router.include_router(push.router, prefix="/api")
# The account's picture (Settings → Account): PUT/DELETE /api/auth/avatar,
# GET /api/avatars/{user_id}/{version}.
router.include_router(avatars.router, prefix="/api")
# Public: whether this is a public demo (FAMILY_DEMO=1) and its next reset.
router.include_router(demo.router, prefix="/api")
