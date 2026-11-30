"""Execute one claimed sync run."""

import logging
import time
import uuid
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import Engine, delete, or_, select
from sqlalchemy.orm import Session, defer

from app import publishing, syncs
from app.config import Settings
from app.crawl.extract import (
    EXTRACTOR_VERSION,
    Excluded,
    extract,
    header_directives,
    robots_directives,
)
from app.crawl.fetch import Fetcher, FetchError
from app.crawl.policy import PolicyError, host_of, normalize_url
from app.crawl.robots import Robots, load_robots
from app.crawl.sitemap import Discovery, Limits, discover
from app.identity import now
from app.models import Site, SiteHost, Source

log = logging.getLogger("sitemaprelay.sync")

GONE = {401: "unauthorized", 404: "not_found", 410: "gone"}
RATE_LIMIT_STRIKES = 3
MAX_WAIT_SECONDS = 30


class Interrupted(Exception):
    """The worker is shutting down."""


class SyncJob:
    def __init__(
        self,
        engine: Engine,
        settings: Settings,
        fetcher: Fetcher,
        run_id: uuid.UUID,
        token: str,
        sleep: Callable[[float], None] = time.sleep,
        stopping: Callable[[], bool] = lambda: False,
        heartbeat: Callable[[], None] = lambda: None,
    ):
        self.engine = engine
        self.settings = settings
        self.fetcher = fetcher
        self.run_id = run_id
        self.token = token
        self.sleep = sleep
        self.stopping = stopping
        self.heartbeat = heartbeat
        self.robots: dict[str, Robots] = {}
        self.visited: set[str] = set()
        self.strikes: dict[str, int] = {}

    def held(self, exclusive: bool = False):
        return syncs.held(self.engine, self.settings, self.run_id, self.token, exclusive)

    def execute(self) -> None:
        try:
            self._execute()
        except syncs.Superseded:
            log.info("run %s superseded; nothing more is published", self.run_id)
        except Interrupted:
            self._release()
        except Exception:
            log.exception("run %s failed unexpectedly", self.run_id)
            try:
                self._retry_or_fail("internal_error", "The sync hit an internal error.")
            except syncs.Superseded:
                pass

    def pause(self, host: str) -> None:
        """Renew the lease, honor shutdown, and space out requests to one host."""
        if self.stopping():
            raise Interrupted()
        if host in self.visited:
            delay = self.settings.crawl_delay_seconds
            if host in self.robots:
                delay = max(delay, min(self.robots[host].crawl_delay, 10))
            self.sleep(delay)
        self.visited.add(host)
        self.heartbeat()
        with self.held():
            pass

    def _robots(self, host: str) -> Robots:
        if host not in self.robots:
            self.pause(host)
            self.robots[host] = load_robots(self.fetcher, host, self.hosts)
        return self.robots[host]

    def _execute(self) -> None:
        with self.held() as (db, site, _):
            origin, configured = site.origin, site.sitemap_url
            self.hosts = set(
                db.scalars(
                    select(SiteHost.host).where(
                        SiteHost.site_id == site.id, SiteHost.verified_at.is_not(None)
                    )
                )
            )
        robots = self._robots(host_of(origin))
        found = discover(
            self.fetcher,
            origin,
            configured,
            self.hosts,
            robots,
            Limits(
                max_urls=self.settings.crawl_max_urls,
                max_sitemaps=self.settings.crawl_max_sitemaps,
                max_depth=self.settings.crawl_max_sitemap_depth,
                max_bytes=self.settings.crawl_max_sitemap_bytes,
            ),
            self.pause,
        )
        if not found.read:
            self._retry_or_fail(
                found.code or "sitemap_unreachable",
                found.message or "No sitemap could be read.",
            )
            return
        for source_id in self._register(found):
            self._process(source_id)
        self._complete()

    def _register(self, found: Discovery) -> list[uuid.UUID]:
        """Record the listed URLs, reconcile removals, and return the work still to do."""
        with self.held() as (db, site, run):
            listed = [(u, True) for u in found.urls] + [(u, False) for u in found.rejected]
            lean = select(Source).options(defer(Source.document))
            known = {s.url: s for s in db.scalars(lean.where(Source.site_id == site.id))}
            if found.complete and not listed and known:
                # An empty sitemap is far more often a fault than an emptied website.
                found.problem("sitemap_empty", "The sitemap is empty; earlier pages were kept.")
            for url, in_scope in listed:
                source = known.get(url)
                if source is None:
                    source = Source(site_id=site.id, url=url, state="pending")
                    db.add(source)
                    known[url] = source
                source.listed_run_id = run.id
                if not in_scope and source.processed_run_id != run.id:
                    source.state, source.reason_code = "skipped", "out_of_scope"
                    source.processed_run_id = run.id
                    run.skipped += 1
            db.flush()
            run.discovery_complete = found.complete
            run.failure_code = None if found.complete else found.code
            run.failure_message = None if found.complete else found.message[:500]
            if found.complete:
                gone = db.scalars(
                    lean.where(
                        Source.site_id == site.id,
                        or_(Source.listed_run_id.is_(None), Source.listed_run_id != run.id),
                    )
                ).all()
                publishing.delete_sources(db, site.id, list(gone), now())
                run.removed += len(gone)
            run.discovered = len(listed)
            db.flush()
            in_scope = set(found.urls)
            pending = db.execute(
                select(Source.id, Source.url)
                .where(
                    Source.site_id == site.id,
                    Source.listed_run_id == run.id,
                    or_(Source.processed_run_id.is_(None), Source.processed_run_id != run.id),
                )
                .order_by(Source.url)
            ).all()
            return [i for i, url in pending if url in in_scope]

    def _process(self, source_id: uuid.UUID) -> None:
        with Session(self.engine) as db:
            source = db.get(Source, source_id)
            if source is None:
                return
            url, etag, modified = source.url, source.etag, source.last_modified
            # Validators are only trusted for a copy made by the current extractor.
            have_copy = (
                source.document is not None and source.extractor_version == EXTRACTOR_VERSION
            )
        host = host_of(url)
        robots = self._robots(host)
        if not robots.available:
            return self._record_failure(source_id, "robots_unavailable")
        if not robots.allows(url):
            return self._record_excluded(source_id, "robots_disallowed")
        if self.strikes.get(host, 0) >= RATE_LIMIT_STRIKES:
            return self._record_failure(source_id, "rate_limited")

        headers = {}
        if have_copy and etag:
            headers["If-None-Match"] = etag
        if have_copy and modified:
            headers["If-Modified-Since"] = modified
        self.pause(host)
        try:
            response = self.fetcher.fetch(
                url, self.hosts, self.settings.crawl_max_page_bytes, headers
            )
        except FetchError as exc:
            if exc.code == "out_of_scope":
                return self._record_excluded(source_id, "redirect_out_of_scope")
            if exc.code == "too_large":
                return self._record_excluded(source_id, "too_large")
            return self._record_failure(source_id, exc.code)

        status = response.status
        if status == 429:
            self.strikes[host] = self.strikes.get(host, 0) + 1
            wait = response.headers.get("retry-after", "")
            self.sleep(min(int(wait), MAX_WAIT_SECONDS) if wait.isdigit() else 5)
            return self._record_failure(source_id, "rate_limited")
        self.strikes[host] = 0
        if status in GONE:
            return self._record_excluded(source_id, GONE[status])
        if status == 304:
            if not headers:
                return self._record_failure(source_id, "unexpected_status")
            noindex, limit = robots_directives(header_directives(response.headers))
            if noindex:
                return self._record_excluded(source_id, "noindex")
            if limit is None:
                return self._record_unchanged(source_id)
            return self._record_failure(source_id, "unexpected_status", forget=True)
        if status != 200:
            return self._record_failure(
                source_id, "server_error" if status >= 500 else "unexpected_status"
            )
        try:
            document, declared = extract(response.body, response.headers, response.url)
            canonical = declared or response.url
            canonical_host = host_of(canonical)
            if canonical_host not in self.hosts:
                raise Excluded("canonical_out_of_scope")
        except Excluded as exc:
            return self._record_excluded(source_id, exc.reason)
        except PolicyError:
            return self._record_excluded(source_id, "canonical_out_of_scope")
        except Exception:
            # One page that breaks the parser must not sink the whole run.
            log.exception("run %s: extraction failed for source %s", self.run_id, source_id)
            return self._record_failure(source_id, "extraction_error", forget=True)
        canonical = normalize_url(canonical)
        if canonical != url:
            rules = self._robots(canonical_host)
            if not rules.available:
                return self._record_failure(source_id, "robots_unavailable")
            if not rules.allows(canonical):
                return self._record_excluded(source_id, "robots_disallowed")
        self._record_indexed(source_id, canonical, document, response.headers)

    def _record_indexed(self, source_id, canonical, document, headers) -> None:
        with self.held() as (db, site, run):
            source = db.get_one(Source, source_id)
            previous = source.canonical_url
            same = source.content_hash == document.content_hash and previous == canonical
            source.state, source.reason_code = "indexed", None
            source.canonical_url = canonical
            source.document = document.as_json()
            source.extractor_version = EXTRACTOR_VERSION
            source.content_hash = document.content_hash
            etag = headers.get("etag")
            modified = headers.get("last-modified")
            source.etag = etag if etag and len(etag) <= 500 else None
            source.last_modified = modified if modified and len(modified) <= 100 else None
            source.fetched_at = now()
            source.processed_run_id = run.id
            run.indexed += 1
            run.unchanged += same
            publishing.republish(db, site.id, {previous, canonical, source.url}, now())

    def _record_unchanged(self, source_id) -> None:
        with self.held() as (db, site, run):
            source = db.get_one(Source, source_id)
            source.state, source.reason_code = "indexed", None
            source.fetched_at = now()
            source.processed_run_id = run.id
            run.indexed += 1
            run.unchanged += 1
            publishing.republish(db, site.id, {source.canonical_url, source.url}, now())

    def _record_excluded(self, source_id, reason: str) -> None:
        with self.held() as (db, site, run):
            source = db.get_one(Source, source_id)
            previous = source.canonical_url
            source.state, source.reason_code = "skipped", reason
            source.canonical_url = source.document = source.content_hash = None
            source.etag = source.last_modified = None
            source.page_id = None
            source.fetched_at = now()
            source.processed_run_id = run.id
            run.skipped += 1
            publishing.republish(db, site.id, {previous, source.url}, now())

    def _record_failure(self, source_id, reason: str, forget: bool = False) -> None:
        """A temporary problem: the last eligible copy stays published."""
        with self.held() as (db, _, run):
            source = db.get_one(Source, source_id)
            source.state, source.reason_code = "failed", reason
            if forget:
                source.etag = source.last_modified = None
            source.fetched_at = now()
            source.processed_run_id = run.id
            run.failed += 1

    def _complete(self) -> None:
        with self.held(exclusive=True) as (db, site, run):
            if not run.discovery_complete:
                syncs.finish(run, "partial", run.failure_code, run.failure_message)
            elif run.failed and not run.indexed:
                syncs.finish(run, "failed", "all_pages_failed", "No page could be fetched.")
            elif run.failed:
                syncs.finish(
                    run,
                    "partial",
                    "some_pages_failed",
                    "Some pages could not be fetched. Their earlier copies were kept.",
                )
            else:
                syncs.finish(run, "succeeded")
                site.last_successful_sync_at = run.finished_at

    def _retry_or_fail(self, code: str, message: str) -> None:
        with self.held() as (db, _, run):
            if run.attempts < self.settings.sync_max_attempts:
                delay = self.settings.sync_retry_seconds * 4 ** (run.attempts - 1)
                run.status = "queued"
                run.run_after = now() + timedelta(seconds=delay)
                run.lease_token = run.lease_expires_at = None
                run.failure_code, run.failure_message = code, message[:500]
            else:
                syncs.finish(run, "failed", code, message)

    def _release(self) -> None:
        """Hand the run back on shutdown without spending an attempt."""
        try:
            with self.held() as (_, _, run):
                run.status = "queued"
                run.run_after = now()
                run.attempts -= 1
                run.lease_token = run.lease_expires_at = None
        except syncs.Superseded:
            pass


def delete_retired_sites(engine: Engine) -> int:
    with Session(engine) as db, db.begin():
        ids = db.scalars(
            select(Site.id)
            .where(Site.status == "deleting")
            .limit(10)
            .with_for_update(skip_locked=True)
        ).all()
        if ids:
            # Sources reference pages without a cascade, so they go first.
            db.execute(delete(Source).where(Source.site_id.in_(ids)))
            db.execute(delete(Site).where(Site.id.in_(ids)))
        return len(ids)
