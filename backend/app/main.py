import logging

from fastapi import FastAPI, Response

from app.api import auth, health, operator, public, sites, workspaces
from app.config import Settings, get_settings
from app.crawl.fetch import Fetcher
from app.dns import txt_lookup
from app.embeddings import Embedder
from app.errors import register_error_handlers
from app.install import DOCS_PATH, DOCUMENTATION
from app.metrics import RequestStats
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
    nameservers = [n.strip() for n in settings.dns_nameservers.split(",") if n.strip()]
    app.state.txt_lookup = txt_lookup(nameservers)
    app.state.embedder = Embedder(settings)
    app.state.request_stats = RequestStats()
    app.state.fetcher = Fetcher(timeout=settings.install_check_timeout_seconds)
    app.add_middleware(
        HttpGuard, allowed_origins=settings.allowed_origins, stats=app.state.request_stats
    )
    register_error_handlers(app)
    for module in (health, auth, operator, workspaces, sites, public):
        app.include_router(module.router)

    @app.get(DOCS_PATH, include_in_schema=False)
    def agent_documentation():
        return Response(DOCUMENTATION, media_type="text/markdown; charset=utf-8")

    if settings.static_dir and (settings.static_dir / "index.html").is_file():
        mount_frontend(app, settings.static_dir)
    return app
