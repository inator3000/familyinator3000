from fastapi import APIRouter

from app.transport.http import events, families, people, tree, workspaces

router = APIRouter()
router.include_router(workspaces.router, prefix="/api")
router.include_router(people.router, prefix="/api")
router.include_router(families.router, prefix="/api")
router.include_router(events.router, prefix="/api")
router.include_router(tree.router, prefix="/api")
