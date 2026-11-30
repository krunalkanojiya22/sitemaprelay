import logging

from fastapi import FastAPI

from app.api import health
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
    app.add_middleware(HttpGuard)
    register_error_handlers(app)
    app.include_router(health.router)
    if settings.static_dir and (settings.static_dir / "index.html").is_file():
        mount_frontend(app, settings.static_dir)
    return app
