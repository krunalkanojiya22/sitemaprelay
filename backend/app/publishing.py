"""Keep pages and passages equal to what the eligible sources of a site say.

A page exists while at least one source holds an eligible copy for its canonical URL, so
retiring one alias never removes a page another source still represents. If the canonical
URL is itself listed and excluded, its aliases cannot bring the page back.
"""

import hashlib
import uuid

from sqlalchemy import delete, func, literal_column, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, defer

from app.crawl.policy import host_of
from app.models import EmbeddingTask, Page, Passage, Source

LANGUAGE = "english"


def _drop_page(db: Session, page: Page) -> None:
    db.execute(
        update(Source)
        .where(Source.site_id == page.site_id, Source.page_id == page.id)
        .values(page_id=None)
    )
    db.delete(page)
    db.flush()


def republish(db: Session, site_id: uuid.UUID, urls, now) -> None:
    db.flush()
    for url in sorted({u for u in urls if u}):
        _republish_one(db, site_id, url, now)


def _republish_one(db: Session, site_id: uuid.UUID, url: str, now) -> None:
    page = db.scalar(select(Page).where(Page.site_id == site_id, Page.url == url))
    blocked = db.scalar(
        select(Source.id).where(
            Source.site_id == site_id, Source.url == url, Source.state == "skipped"
        )
    )
    candidates = (
        []
        if blocked
        else db.scalars(
            select(Source)
            .where(
                Source.site_id == site_id,
                Source.canonical_url == url,
                Source.document.is_not(None),
            )
            .order_by((Source.url != url), Source.url)
        ).all()
    )
    if not candidates:
        if page:
            _drop_page(db, page)
        return
    winner = candidates[0]
    document = winner.document
    if page is None:
        page = Page(
            site_id=site_id,
            url=url,
            title=document["title"],
            headings=document["headings"],
            content_hash="",
            search_vector=_page_vector(document),
            snippet_limit=document["snippet_limit"],
            last_indexed_at=now,
        )
        db.add(page)
        db.flush()
    if page.content_hash != winner.content_hash:
        page.title = document["title"]
        page.headings = document["headings"]
        page.snippet_limit = document["snippet_limit"]
        page.content_hash = winner.content_hash
        page.search_vector = _page_vector(document)
        _write_passages(db, page, document)
    page.last_indexed_at = now
    # Sources that no longer point here must let go of the page.
    db.execute(
        update(Source)
        .where(Source.site_id == site_id, Source.page_id == page.id)
        .values(page_id=None)
    )
    for source in candidates:
        source.page_id = page.id
    db.flush()


def _digest(heading: str, text: str) -> str:
    return hashlib.sha256(f"{heading}\x00{text}".encode()).hexdigest()


def _vector(title: str, heading: str, text: str):
    def weighted(value: str, weight: str):
        # setweight takes the "char" type, so the weight is an SQL literal, not a parameter.
        return func.setweight(func.to_tsvector(LANGUAGE, value), literal_column(f"'{weight}'"))

    return weighted(title, "A").op("||")(weighted(heading, "B")).op("||")(weighted(text, "C"))


def _page_vector(document: dict):
    body = " ".join(item["text"] for item in document["passages"])
    return _vector(document["title"], " ".join(document["headings"]), body)


def embedding_input(title: str, heading: str, text: str) -> str:
    return f"{title}\n{heading}\n{text}"


def embedding_hash(title: str, heading: str, text: str) -> str:
    return hashlib.sha256(embedding_input(title, heading, text).encode()).hexdigest()


def queue_embedding(db: Session, site_id: uuid.UUID, passage_id: uuid.UUID) -> None:
    db.execute(
        insert(EmbeddingTask)
        .values(site_id=site_id, passage_id=passage_id)
        .on_conflict_do_update(index_elements=["site_id", "passage_id"], set_={"attempts": 0})
    )


def _write_passages(db: Session, page: Page, document: dict) -> None:
    """Replace changed passages; unchanged ones keep their id (and later their embedding)."""
    existing: dict[str, list[Passage]] = {}
    for row in db.scalars(
        select(Passage)
        .where(Passage.site_id == page.site_id, Passage.page_id == page.id)
        .order_by(Passage.ordinal)
    ):
        existing.setdefault(row.content_hash, []).append(row)
    for ordinal, item in enumerate(document["passages"]):
        digest = _digest(item["heading"], item["text"])
        vector = _vector(page.title, item["heading"], item["text"])
        embed = embedding_hash(page.title, item["heading"], item["text"])
        if existing.get(digest):
            row = existing[digest].pop(0)
            row.ordinal = ordinal
            row.search_vector = vector  # the title may have changed
            if row.embed_hash != embed:
                row.embed_hash = embed
                db.flush()
                queue_embedding(db, page.site_id, row.id)
            continue
        row = Passage(
            id=uuid.uuid4(),
            site_id=page.site_id,
            page_id=page.id,
            ordinal=ordinal,
            heading=item["heading"],
            text=item["text"],
            content_hash=digest,
            embed_hash=embed,
            search_vector=vector,
        )
        db.add(row)
        db.flush()
        queue_embedding(db, page.site_id, row.id)
    stale = [row.id for rows in existing.values() for row in rows]
    if stale:
        db.execute(delete(Passage).where(Passage.id.in_(stale)))
    db.flush()


def delete_sources(db: Session, site_id: uuid.UUID, sources: list[Source], now) -> None:
    affected = set()
    for source in sources:
        affected |= {source.url, source.canonical_url}
        db.delete(source)
    db.flush()
    republish(db, site_id, affected, now)


def remove_host(db: Session, site_id: uuid.UUID, host: str) -> None:
    query = select(Source).where(Source.site_id == site_id).options(defer(Source.document))
    sources = db.scalars(query).all()
    gone = [
        s
        for s in sources
        if host_of(s.url) == host or (s.canonical_url and host_of(s.canonical_url) == host)
    ]
    now = db.scalar(select(func.now()))
    delete_sources(db, site_id, gone, now)
    for page in db.scalars(select(Page).where(Page.site_id == site_id)):
        if host_of(page.url) == host:
            _drop_page(db, page)
