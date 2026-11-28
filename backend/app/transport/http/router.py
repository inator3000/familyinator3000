from fastapi import APIRouter

from app.infrastructure.file_store import get_file_store
from app.infrastructure.import_archives import get_import_archives
from app.transport.http import (
    dates,
    events,
    exports,
    families,
    import_uploads,
    imports,
    maps,
    media,
    media_uploads,
    name_forms,
    people,
    places,
    preferences,
    research,
    search,
    sources,
    timeline,
    tree,
    workspaces,
)

router = APIRouter()
router.include_router(
    workspaces.create_router(file_store=get_file_store, import_archives=get_import_archives),
    prefix="/api",
)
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
