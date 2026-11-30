import logging

from fastapi import FastAPI

from app.api import auth, health, operator, workspaces
from app.config import Settings, get_settings
from app.errors import register_error_handlers
from app.middleware import HttpGuard
from app.static import mount_frontend


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # The contract in contracts/openapi.yaml is authoritative, so no generated docs are served.
    app = FastAPI(
        title="SitemapRelay",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,
    )
    app.state.settings = settings
    app.add_middleware(HttpGuard, allowed_origins=settings.allowed_origins)
    register_error_handlers(app)
    for module in (health, auth, operator, workspaces):
        app.include_router(module.router)
    if settings.static_dir and (settings.static_dir / "index.html").is_file():
        mount_frontend(app, settings.static_dir)
    return app
