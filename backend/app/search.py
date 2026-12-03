"""Site-scoped retrieval: weighted keyword search, fused with exact vector search."""

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import func, literal_column, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import schemas
from app.config import Settings
from app.crawl.policy import PolicyError, host_of, normalize_url
from app.embeddings import Embedder, ModelError
from app.errors import ApiError
from app.models import Page, Passage, PassageEmbedding, SearchStat, Site, SiteHost, SyncRun
from app.publishing import LANGUAGE

log = logging.getLogger("sitemaprelay.search")

CANDIDATES = 50
RRF_K = 60
MAX_EXCERPT = 300
# Divide the rank by itself + 1, keeping scores comparable across document lengths.
RANK_NORMALIZATION = 32


@dataclass
class QueryVector:
    vector: list[float] | None
    fallback: str  # "none", or why semantic retrieval was skipped


def not_found() -> ApiError:
    return ApiError(404, "not_found", "Not found.")


def active_site(db: Session, site_key: str) -> Site:
    site = db.scalar(select(Site).where(Site.site_key == site_key, Site.status == "active"))
    if site is None:
        raise not_found()
    return site


def _current_embeddings(settings: Settings, site_id: uuid.UUID):
    """Conditions that admit only vectors of the active model for the current text."""
    return (
        PassageEmbedding.site_id == site_id,
        PassageEmbedding.model == settings.embedding_model,
        PassageEmbedding.revision == settings.embedding_revision,
        Passage.site_id == PassageEmbedding.site_id,
        Passage.id == PassageEmbedding.passage_id,
        Passage.embed_hash == PassageEmbedding.input_hash,
    )


def query_vector(
    db: Session, settings: Settings, embedder: Embedder, site_id: uuid.UUID, query: str
) -> QueryVector:
    if not settings.hybrid_enabled:
        return QueryVector(None, "disabled")
    covered = db.scalar(
        select(PassageEmbedding.passage_id).where(*_current_embeddings(settings, site_id)).limit(1)
    )
    db.rollback()  # hold no transaction open while the model works
    if covered is None:
        return QueryVector(None, "not_indexed")
    try:
        return QueryVector(embedder.embed_query(query), "none")
    except ModelError as exc:
        log.warning("semantic retrieval skipped: %s", exc.reason)
        return QueryVector(None, exc.reason)


def _tsquery(query: str):
    return func.websearch_to_tsquery(literal_column(f"'{LANGUAGE}'"), query)


def keyword_ranking(db: Session, site_id: uuid.UUID, query: str) -> list[uuid.UUID]:
    tsquery = _tsquery(query)
    # ts_rank saturates on repeated words, so a title match is not drowned by body repetition.
    rank = func.ts_rank(Page.search_vector, tsquery, RANK_NORMALIZATION)
    return list(
        db.scalars(
            select(Page.id)
            .where(Page.site_id == site_id, Page.search_vector.op("@@")(tsquery))
            .order_by(rank.desc(), Page.url)
            .limit(CANDIDATES)
        )
    )


def semantic_ranking(
    db: Session, settings: Settings, site_id: uuid.UUID, vector: list[float]
) -> list[tuple[uuid.UUID, uuid.UUID]]:
    """(page, closest passage), best page first. Exact cosine within the site."""
    distance = PassageEmbedding.embedding.cosine_distance(vector)
    closest = (
        select(
            Passage.page_id.label("page_id"),
            Passage.id.label("passage_id"),
            distance.label("distance"),
        )
        .where(*_current_embeddings(settings, site_id))
        .where(distance <= 1 - settings.semantic_min_similarity)
        .distinct(Passage.page_id)
        .order_by(Passage.page_id, distance, Passage.ordinal)
        .subquery()
    )
    rows = db.execute(
        select(closest.c.page_id, closest.c.passage_id)
        .join(Page, Page.id == closest.c.page_id)
        .order_by(closest.c.distance, Page.url)
        .limit(CANDIDATES)
    )
    return [(r.page_id, r.passage_id) for r in rows]


def fuse(*rankings: list) -> dict:
    """Reciprocal rank fusion: each ranking adds 1 / (k + position) to an item's score."""
    scores: dict = {}
    for ranking in rankings:
        for position, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1 / (RRF_K + position)
    return scores


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[: max(limit - 1, 0)]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip() + "…"


def _excerpt(db: Session, page: Page, query: str, passage_id: uuid.UUID | None) -> str | None:
    limit = MAX_EXCERPT if page.snippet_limit is None else min(page.snippet_limit, MAX_EXCERPT)
    if limit <= 0:
        return None
    tsquery = _tsquery(query)
    here = (Passage.site_id == page.site_id, Passage.page_id == page.id)
    # Prefer the passage that matches the words; else the closest in meaning; else the first.
    text = db.scalar(
        select(Passage.text)
        .where(*here, Passage.search_vector.op("@@")(tsquery))
        .order_by(func.ts_rank_cd(Passage.search_vector, tsquery).desc(), Passage.ordinal)
        .limit(1)
    )
    if text is not None:
        # Window around the match. The markers are control characters, removed again.
        options = "StartSel=\x01, StopSel=\x02, MaxWords=45, MinWords=25"
        headline = db.scalar(
            select(func.ts_headline(literal_column(f"'{LANGUAGE}'"), text, tsquery, options))
        )
        fragment = headline.replace("\x01", "").replace("\x02", "").strip()
        if not fragment:
            return _clip(text, limit)
        if not text.startswith(fragment):
            fragment, original = "…" + fragment, fragment
        else:
            original = fragment
        if not text.rstrip().endswith(original):
            fragment += "…"
        return _clip(fragment, limit)
    if passage_id is not None:
        text = db.scalar(select(Passage.text).where(*here, Passage.id == passage_id))
    if text is None:
        text = db.scalar(select(Passage.text).where(*here).order_by(Passage.ordinal).limit(1))
    return _clip(text, limit) if text else None


def _eligible(url: str, hosts: set[str]) -> bool:
    try:
        return normalize_url(url) == url and host_of(url) in hosts
    except PolicyError:
        return False


def _index_status(db: Session, site_id: uuid.UUID) -> str:
    if db.scalar(select(Page.id).where(Page.site_id == site_id).limit(1)):
        return "ready"
    pending = db.scalar(
        select(SyncRun.id)
        .where(SyncRun.site_id == site_id, SyncRun.status.in_(("queued", "running")))
        .limit(1)
    )
    return "indexing" if pending else "empty"


def search(
    db: Session,
    settings: Settings,
    site_key: str,
    query: str,
    limit: int,
    semantic: QueryVector,
    count: bool = True,
) -> schemas.SearchResponse:
    """count=False keeps benchmark runs out of the visitor search statistics."""
    # Checked again here: the site may have been disabled while the model was working.
    site = active_site(db, site_key)
    keywords = keyword_ranking(db, site.id, query)
    passages: dict = {}
    scores = fuse(keywords)
    mode = "keyword"
    if semantic.vector is not None:
        ranked = semantic_ranking(db, settings, site.id, semantic.vector)
        passages = dict(ranked)
        scores = fuse(keywords, [page for page, _ in ranked])
        mode = "hybrid"
    pages = {
        p.id: p
        for p in db.scalars(select(Page).where(Page.site_id == site.id, Page.id.in_(scores)))
    }
    hosts = set(
        db.scalars(
            select(SiteHost.host).where(
                SiteHost.site_id == site.id, SiteHost.verified_at.is_not(None)
            )
        )
    )
    ordered = sorted(pages.values(), key=lambda p: (-scores[p.id], p.url))
    results = [
        schemas.SearchResult(
            title=page.title,
            url=page.url,
            excerpt=_excerpt(db, page, query, passages.get(page.id)),
            last_indexed_at=page.last_indexed_at,
        )
        for page in [p for p in ordered if _eligible(p.url, hosts)][:limit]
    ]
    response = schemas.SearchResponse(
        site_origin=site.origin,
        query=query,
        mode=mode,
        index_status=_index_status(db, site.id),
        results=results,
    )
    if count:
        _count(db, site.id, mode, semantic.fallback)
    db.commit()
    return response


def _count(db: Session, site_id: uuid.UUID, mode: str, fallback: str) -> None:
    db.execute(
        insert(SearchStat)
        .values(site_id=site_id, day=func.current_date(), mode=mode, fallback=fallback, count=1)
        .on_conflict_do_update(
            index_elements=["site_id", "day", "mode", "fallback"],
            set_={"count": SearchStat.count + 1},
        )
    )
