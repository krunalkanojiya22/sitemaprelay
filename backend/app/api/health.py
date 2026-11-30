from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.db import get_engine
from app.schema_state import check_readiness

router = APIRouter()


@router.get("/healthz")
def healthz():
    return {"status": "ok"}


@router.get("/readyz")
def readyz():
    # Ollama is deliberately absent: keyword service stays ready during a model outage.
    database, schema = check_readiness(get_engine())
    ready = database and schema
    return JSONResponse(
        {
            "status": "ready" if ready else "not_ready",
            "checks": {
                "database": "ok" if database else "unavailable",
                "schema": "ok" if schema else "unavailable",
            },
        },
        status_code=200 if ready else 503,
    )
