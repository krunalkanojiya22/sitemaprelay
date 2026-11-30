from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app import ratelimit, schemas, search
from app.deps import ClientIp, Config, Db
from app.embeddings import Embedder
from app.errors import ApiError

router = APIRouter(prefix="/api/public/sites")

MAX_QUERY = 256


def embedder(request: Request) -> Embedder:
    return request.app.state.embedder


Model = Annotated[Embedder, Depends(embedder)]


@router.get("/{site_key}/search")
def public_search(
    site_key: str,
    db: Db,
    settings: Config,
    ip: ClientIp,
    model: Model,
    q: Annotated[str, Query()],
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
) -> schemas.SearchResponse:
    # Caller first, so one noisy caller cannot spend the site's allowance.
    window = settings.search_window_seconds
    ratelimit.hit(settings, f"search-ip:{ip}", settings.search_limit_per_caller, window)
    query = q.replace("\x00", "").strip()
    if not 1 <= len(query) <= MAX_QUERY:
        raise ApiError(422, "validation_error", f"Enter 1 to {MAX_QUERY} characters.")
    site = search.active_site(db, site_key[:64])
    ratelimit.hit(settings, f"search-site:{site.id}", settings.search_limit_per_site, window)
    semantic = search.query_vector(db, settings, model, site.id, query)
    return search.search(db, settings, site_key[:64], query, limit, semantic)
