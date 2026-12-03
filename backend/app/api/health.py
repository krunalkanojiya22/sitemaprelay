import hmac

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from app import metrics
from app.db import get_engine
from app.errors import ApiError
from app.schema_state import check_readiness

router = APIRouter()


@router.get("/healthz")
def healthz():
    return {"status": "ok"}


@router.get("/readyz")
def readyz(request: Request):
    # The model is reported but never decides readiness: keyword service stays ready
    # during a model outage.
    database, schema = check_readiness(get_engine())
    ready = database and schema
    return JSONResponse(
        {
            "status": "ready" if ready else "not_ready",
            "checks": {
                "database": "ok" if database else "unavailable",
                "schema": "ok" if schema else "unavailable",
                "model": request.app.state.embedder.probe(),
            },
        },
        status_code=200 if ready else 503,
    )


@router.get("/metrics")
def scrape(request: Request):
    token = request.app.state.settings.metrics_token
    if not token:
        raise ApiError(404, "not_found", "Not found.")
    given = request.headers.get("authorization", "")
    if not hmac.compare_digest(given.encode(), f"Bearer {token}".encode()):
        raise ApiError(401, "unauthenticated", "A metrics token is required.")
    body = metrics.render(
        request.app.state.request_stats, get_engine(), request.app.state.embedder.probe()
    )
    return PlainTextResponse(body, media_type="text/plain; version=0.0.4; charset=utf-8")
