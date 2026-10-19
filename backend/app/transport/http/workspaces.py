from inator_backend_kit import create_workspaces_router

from app.transport.dependencies import jwt_workspace_config

router = create_workspaces_router(jwt_workspace_config)
