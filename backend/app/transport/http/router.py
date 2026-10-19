from fastapi import APIRouter

from app.transport.http import workspaces

router = APIRouter()
router.include_router(workspaces.router, prefix="/api")
