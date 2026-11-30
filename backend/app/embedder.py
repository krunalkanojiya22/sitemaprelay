"""The single embedding worker: turns queued passages into vectors."""

import logging
import signal
import threading
from pathlib import Path

from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_engine
from app.embeddings import DOCUMENT_PREFIX, Embedder, ModelError
from app.models import EmbeddingTask, Page, Passage, PassageEmbedding, Site
from app.publishing import embedding_input
from app.schema_state import check_readiness

log = logging.getLogger("sitemaprelay.embedder")
HEARTBEAT = Path("/tmp/embedder-heartbeat")
MAX_ATTEMPTS = 5
IDLE_SECONDS = 2


def backfill(engine: Engine, settings: Settings) -> int:
    """Queue published passages that have no vector from the active model for their text."""
    current = (
        select(PassageEmbedding.passage_id)
        .where(
            PassageEmbedding.site_id == Passage.site_id,
            PassageEmbedding.passage_id == Passage.id,
            PassageEmbedding.input_hash == Passage.embed_hash,
            PassageEmbedding.model == settings.embedding_model,
            PassageEmbedding.revision == settings.embedding_revision,
        )
        .exists()
    )
    statement = (
        insert(EmbeddingTask)
        .from_select(["site_id", "passage_id"], select(Passage.site_id, Passage.id).where(~current))
        .on_conflict_do_nothing()
        .returning(EmbeddingTask.passage_id)
    )
    with engine.begin() as conn:
        return len(conn.execute(statement).all())


def _batch(engine: Engine, size: int):
    with Session(engine) as db:
        return db.execute(
            select(
                Passage.site_id,
                Passage.id,
                Passage.embed_hash,
                Page.title,
                Passage.heading,
                Passage.text,
            )
            .select_from(EmbeddingTask)
            .join(
                Passage,
                (Passage.site_id == EmbeddingTask.site_id)
                & (Passage.id == EmbeddingTask.passage_id),
            )
            .join(Page, (Page.site_id == Passage.site_id) & (Page.id == Passage.page_id))
            .join(Site, Site.id == Passage.site_id)
            .where(EmbeddingTask.attempts < MAX_ATTEMPTS, Site.status != "deleting")
            .order_by(EmbeddingTask.created_at, EmbeddingTask.passage_id)
            .limit(size)
        ).all()


def store(engine: Engine, settings: Settings, row, vector: list[float]) -> bool:
    """Write the vector only if the passage still says what was embedded."""
    with Session(engine) as db, db.begin():
        current = db.scalar(
            select(Passage.embed_hash)
            .where(Passage.site_id == row.site_id, Passage.id == row.id)
            .with_for_update(read=True)
        )
        if current != row.embed_hash:
            return False  # changed or gone; publishing queued the new text
        values = {
            "model": settings.embedding_model,
            "revision": settings.embedding_revision,
            "input_hash": row.embed_hash,
            "embedding": vector,
            "created_at": func.now(),
        }
        db.execute(
            insert(PassageEmbedding)
            .values(site_id=row.site_id, passage_id=row.id, **values)
            .on_conflict_do_update(index_elements=["site_id", "passage_id"], set_=values)
        )
        db.execute(
            delete(EmbeddingTask).where(
                EmbeddingTask.site_id == row.site_id, EmbeddingTask.passage_id == row.id
            )
        )
        return True


def _embed_rows(embedder: Embedder, rows) -> list[list[float]]:
    texts = [DOCUMENT_PREFIX + embedding_input(r.title, r.heading, r.text) for r in rows]
    return embedder.embed(texts, embedder.settings.embedding_timeout_seconds)


def run_once(engine: Engine, settings: Settings, embedder: Embedder) -> int:
    """Embed one batch. Returns how many vectors were stored. Raises if the model is down."""
    rows = _batch(engine, settings.embedding_batch_size)
    if not rows:
        return 0
    try:
        vectors = _embed_rows(embedder, rows)
    except ModelError as exc:
        if exc.reason != "bad_response":
            raise
        # One input may be the problem: try them singly and count failures against it.
        stored = 0
        for row in rows:
            try:
                stored += store(engine, settings, row, _embed_rows(embedder, [row])[0])
            except ModelError as single:
                if single.reason != "bad_response":
                    raise
                with engine.begin() as conn:
                    conn.execute(
                        update(EmbeddingTask)
                        .where(
                            EmbeddingTask.site_id == row.site_id,
                            EmbeddingTask.passage_id == row.id,
                        )
                        .values(attempts=EmbeddingTask.attempts + 1)
                    )
        return stored
    return sum(store(engine, settings, row, v) for row, v in zip(rows, vectors, strict=True))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    settings = get_settings()
    embedder = Embedder(settings)
    log.info(
        "embedder started; model=%s enabled=%s", settings.embedding_model, settings.hybrid_enabled
    )
    idle_passes = 0
    last_problem = None
    while not stop.is_set():
        wait = IDLE_SECONDS
        try:
            database, schema = check_readiness(get_engine())
            if database and schema:
                HEARTBEAT.touch()
                if settings.hybrid_enabled:
                    if idle_passes % 30 == 0:
                        backfill(get_engine(), settings)
                    stored = run_once(get_engine(), settings, embedder)
                    idle_passes = 0 if stored else idle_passes + 1
                    if stored:
                        log.info("embedded %d passages", stored)
                        wait = 0
                    last_problem = None
        except ModelError as exc:
            if str(exc) != last_problem:  # log a change of state, not every retry
                log.warning("model not usable: %s", exc)
                last_problem = str(exc)
            wait = settings.model_retry_seconds
        except Exception:
            log.exception("embedder pass failed")
        stop.wait(wait)
    log.info("embedder stopped")


if __name__ == "__main__":
    main()
