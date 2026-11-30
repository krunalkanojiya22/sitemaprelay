"""Discovery, publication, reconciliation and job recovery against the fixture web."""

import threading
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError

from app import identity, syncs
from app.models import EmbeddingTask, Page, Passage, Site, Source, SyncRun
from app.worker import run_once
from tests.fakeweb import Reply, html


@pytest.fixture
def live(site, web):
    s = site()
    web.sitemap(s.url("/sitemap.xml"), [s.url("/a"), s.url("/b")])
    web.page(s.url("/a"), "Alpha", "Alpha content about relays.")
    web.page(s.url("/b"), "Beta", "Beta content about harbours.")
    return s


def pages(db, s):
    db.expire_all()
    return {p.url: p for p in db.scalars(select(Page).where(Page.site_id == s.id))}


def passages(db, s):
    db.expire_all()
    query = select(Passage).where(Passage.site_id == s.id)
    return db.scalars(query.order_by(Passage.page_id, Passage.ordinal)).all()


def stored_text(db, s):
    return " ".join(p.text for p in passages(db, s))


def last(s):
    return s.detail()["latest_sync"]


def sync(s, worker):
    assert s.call("post", "/syncs").status_code in (200, 202)
    assert worker.run() == 1
    return last(s)


def reasons(s):
    items = s.call("get", "/sources").json()["items"]
    return {i["url"]: (i["state"], i["reason_code"]) for i in items}


def expire_leases(db):
    db.execute(update(SyncRun).values(lease_expires_at=identity.now() - timedelta(seconds=1)))
    db.commit()


def counts(**values):
    base = dict.fromkeys(
        ("discovered", "pending", "indexed", "unchanged", "skipped", "failed", "removed"), 0
    )
    return base | values


def test_first_sync_publishes_pages_and_keyword_passages(live, worker, db):
    assert worker.run() == 1
    run = last(live)
    assert (run["status"], run["discovery_complete"]) == ("succeeded", True)
    assert run["counts"] == counts(discovered=2, indexed=2)
    detail = live.detail()
    assert detail["page_count"] == 2 and detail["site"]["last_successful_sync_at"]
    assert set(pages(db, live)) == {live.url("/a"), live.url("/b")}
    hits = db.execute(
        text(
            "SELECT count(*) FROM passages WHERE site_id = :s AND search_vector @@ "
            "websearch_to_tsquery('english', 'relay')"
        ),
        {"s": live.id},
    ).scalar()
    assert hits
    assert db.scalar(select(func.count()).select_from(EmbeddingTask)) == len(passages(db, live))
    listed = live.call("get", "/sources").json()["items"]
    assert [i["page_url"] for i in listed] == [live.url("/a"), live.url("/b")]


def test_repeat_sync_leaves_unchanged_content_intact(live, worker, web, db):
    web.page(live.url("/a"), "Alpha", "Alpha content.", etag='"v1"')
    worker.run()
    before = {(p.id, p.content_hash) for p in passages(db, live)}
    page_ids = {p.url: p.id for p in pages(db, live).values()}
    db.execute(text("DELETE FROM embedding_tasks"))
    db.commit()
    run = sync(live, worker)
    assert run["counts"]["indexed"] == run["counts"]["unchanged"] == 2
    assert {(p.id, p.content_hash) for p in passages(db, live)} == before
    assert {p.url: p.id for p in pages(db, live).values()} == page_ids
    assert db.scalar(select(func.count()).select_from(EmbeddingTask)) == 0
    assert sum(r.headers.get("if-none-match") == '"v1"' for r in web.requests) == 1


def test_edits_replace_old_text_and_queue_only_changes(live, worker, web, db):
    worker.run()
    db.execute(text("DELETE FROM embedding_tasks"))
    db.commit()
    web.page(live.url("/a"), "Alpha", "Completely rewritten wording.")
    run = sync(live, worker)
    assert (run["counts"]["indexed"], run["counts"]["unchanged"]) == (2, 1)
    stored = stored_text(db, live)
    assert "rewritten" in stored and "about relays" not in stored
    page_a = pages(db, live)[live.url("/a")]
    queued = set(db.scalars(select(EmbeddingTask.passage_id)))
    assert queued and queued <= {p.id for p in passages(db, live) if p.page_id == page_a.id}


@pytest.mark.parametrize("status", [404, 410, 401])
def test_confirmed_gone_pages_are_removed(live, worker, web, db, status):
    worker.run()
    web.put(live.url("/b"), status=status)
    run = sync(live, worker)
    assert run["counts"]["skipped"] == 1 and run["status"] == "succeeded"
    assert set(pages(db, live)) == {live.url("/a")}


@pytest.mark.parametrize(
    "change,reason",
    [
        (
            lambda web, url: web.page(url, "B", head='<meta name="robots" content="noindex">'),
            "noindex",
        ),
        (lambda web, url: web.page(url, "B", x_robots_tag="noindex"), "noindex"),
        (
            lambda web, url: web.put(url, status=302, location="https://evil.example/"),
            "redirect_out_of_scope",
        ),
        (lambda web, url: web.put(url, b"%PDF", content_type="application/pdf"), "not_html"),
        (lambda web, url: web.put(url, b"x" * 3_000_000, content_type="text/html"), "too_large"),
        (
            lambda web, url: web.page(
                url, "B", head='<link rel="canonical" href="https://evil.example/b">'
            ),
            "canonical_out_of_scope",
        ),
    ],
)
def test_exclusions_remove_published_pages(live, worker, web, db, change, reason):
    worker.run()
    change(web, live.url("/b"))
    sync(live, worker)
    assert reasons(live)[live.url("/b")] == ("skipped", reason)
    assert set(pages(db, live)) == {live.url("/a")}
    assert "harbours" not in stored_text(db, live)


def test_robots_rules_remove_pages_without_fetching_them(live, worker, web, db):
    worker.run()
    web.put(live.url("/robots.txt"), b"User-agent: *\nDisallow: /b\n")
    sync(live, worker)
    assert reasons(live)[live.url("/b")] == ("skipped", "robots_disallowed")
    assert set(pages(db, live)) == {live.url("/a")}
    assert web.fetched(live.url("/b")) == 1


@pytest.mark.parametrize(
    "failure,reason",
    [
        (500, "server_error"),
        (503, "server_error"),
        (429, "rate_limited"),
        (403, "unexpected_status"),
        (httpx.ConnectError("x"), "network_error"),
        (httpx.ReadTimeout("x"), "timeout"),
    ],
)
def test_temporary_failures_keep_the_last_copy(live, worker, web, db, failure, reason):
    worker.run()
    succeeded_at = live.detail()["site"]["last_successful_sync_at"]
    if isinstance(failure, int):
        web.put(live.url("/b"), status=failure)
    else:
        web.replies[live.url("/b")] = failure
    run = sync(live, worker)
    assert (run["status"], run["failure_code"]) == ("partial", "some_pages_failed")
    assert reasons(live)[live.url("/b")] == ("failed", reason)
    assert len(pages(db, live)) == 2 and "harbours" in stored_text(db, live)
    assert live.detail()["site"]["last_successful_sync_at"] == succeeded_at


def test_private_address_after_indexing_keeps_copy_and_sends_nothing(live, worker, web, db):
    worker.run()
    web.dns[live.host] = ["10.0.0.8"]
    web.requests.clear()
    assert live.call("post", "/syncs").status_code == 202
    worker.run()
    assert web.requests == [] and len(pages(db, live)) == 2


def test_repeated_rate_limits_stop_requests_to_the_host(site, worker, web):
    s = site()
    urls = [s.url(f"/{i}") for i in range(8)]
    web.sitemap(s.url("/sitemap.xml"), urls)
    for url in urls:
        web.put(url, status=429, retry_after="9999")
    waits = []
    worker.run(sleep=waits.append)
    assert sum(web.fetched(u) for u in urls) == 3
    assert max(waits) <= 30 and last(s)["counts"]["failed"] == 8
    assert last(s)["status"] == "failed"


def test_removals_wait_for_complete_discovery(live, worker, web, db):
    worker.run()
    children = [live.url("/one.xml"), live.url("/two.xml")]
    web.sitemap(live.url("/sitemap.xml"), children, index=True)
    web.sitemap(live.url("/one.xml"), [live.url("/a")])
    run = sync(live, worker)
    assert (run["status"], run["discovery_complete"]) == ("partial", False)
    assert run["counts"]["removed"] == 0 and len(pages(db, live)) == 2
    web.sitemap(live.url("/two.xml"), [live.url("/a")])
    run = sync(live, worker)
    assert (run["status"], run["counts"]["removed"]) == ("succeeded", 1)
    assert set(pages(db, live)) == {live.url("/a")}


def test_an_empty_sitemap_keeps_earlier_pages(live, worker, web, db):
    worker.run()
    web.sitemap(live.url("/sitemap.xml"), [])
    run = sync(live, worker)
    assert (run["status"], run["failure_code"]) == ("partial", "sitemap_empty")
    assert len(pages(db, live)) == 2


def alias(web, s, path, words):
    web.page(s.url(path), "Main", words, head='<link rel="canonical" href="/main">')


def test_aliases_share_a_page_until_the_last_one_goes(site, worker, web, db):
    s = site()
    web.sitemap(s.url("/sitemap.xml"), [s.url("/x"), s.url("/y")])
    alias(web, s, "/x", "Wording from x.")
    alias(web, s, "/y", "Wording from y.")
    worker.run()
    assert set(pages(db, s)) == {s.url("/main")}
    assert "from x." in stored_text(db, s) and "from y." not in stored_text(db, s)
    web.sitemap(s.url("/sitemap.xml"), [s.url("/y")])
    sync(s, worker)
    assert set(pages(db, s)) == {s.url("/main")}
    assert "from y." in stored_text(db, s) and "from x." not in stored_text(db, s)
    web.put(s.url("/y"), status=404)
    sync(s, worker)
    assert pages(db, s) == {} and passages(db, s) == []


def test_excluded_canonical_cannot_be_revived_by_an_alias(site, worker, web, db):
    s = site()
    web.sitemap(s.url("/sitemap.xml"), [s.url("/main"), s.url("/x")])
    web.page(s.url("/main"), "Main", "The original.")
    alias(web, s, "/x", "The copy.")
    worker.run()
    assert "The original." in stored_text(db, s) and "The copy." not in stored_text(db, s)
    web.page(s.url("/main"), "Main", head='<meta name="robots" content="noindex">')
    sync(s, worker)
    assert pages(db, s) == {}


def test_unverified_listed_urls_are_skipped_and_never_fetched(live, worker, web):
    web.sitemap(live.url("/sitemap.xml"), [live.url("/a"), "https://evil.example/z"])
    worker.run()
    assert reasons(live)["https://evil.example/z"] == ("skipped", "out_of_scope")
    assert web.fetched("https://evil.example/z") == 0
    assert last(live)["counts"] == counts(discovered=2, indexed=1, skipped=1)


def test_two_sites_keep_separate_indexes(site, tenant, worker, web, db):
    first = site("one.example.com", workspace=tenant("One"))
    second = site("two.example.com", workspace=tenant("Two"))
    for s, words in ((first, "Apricot orchard."), (second, "Basalt quarry.")):
        web.sitemap(s.url("/sitemap.xml"), [s.url("/a")])
        web.page(s.url("/a"), s.host, words)
    assert worker.run() == 2
    assert "Apricot" in stored_text(db, first) and "Basalt" not in stored_text(db, first)
    assert "Basalt" in stored_text(db, second) and "Apricot" not in stored_text(db, second)


def test_discovery_failure_retries_then_fails(site, worker, db, settings):
    s = site()
    for attempt in range(1, settings.sync_max_attempts + 1):
        assert worker.run() == 1
        run = last(s)
        assert run["attempts"] == attempt
        if attempt < settings.sync_max_attempts:
            assert run["status"] == "queued" and run["retry_at"]
            assert worker.claim() is None  # backing off
            db.execute(update(SyncRun).values(run_after=identity.now()))
            db.commit()
    assert (run["status"], run["failure_code"]) == ("failed", "sitemap_unreachable")
    assert "404" in run["failure_message"]


class Crash(BaseException):
    pass


def test_lost_worker_is_recovered_with_consistent_counts(live, worker, web, db):
    web.replies[live.url("/b")] = Crash()
    first = worker.claim()
    with pytest.raises(Crash):
        worker.job(first).execute()
    assert last(live)["status"] == "running" and len(pages(db, live)) == 1
    assert worker.claim() is None  # the lease is still held
    expire_leases(db)
    web.page(live.url("/b"), "Beta", "Beta content.")
    second = worker.claim()
    assert second[0] == first[0] and second[1] != first[1]
    # The old worker comes back: it may not request or publish anything.
    web.requests.clear()
    worker.job(first).execute()
    assert web.requests == []
    worker.job(second).execute()
    run = last(live)
    assert (run["status"], run["attempts"]) == ("succeeded", 2)
    assert run["counts"] == counts(discovered=2, indexed=2)


def test_a_run_lost_too_often_fails(live, worker, db, settings):
    for _ in range(settings.sync_max_attempts):
        assert worker.claim()
        expire_leases(db)
    assert worker.claim() is None
    assert last(live)["failure_code"] == "worker_lost"


@pytest.mark.parametrize("action", ["disable", "delete", "cancel"])
def test_stopping_during_a_run_prevents_publication(live, worker, web, db, action):
    claimed = worker.claim()

    def stop_mid_fetch(request):
        if action == "disable":
            assert live.call("post", "/disable").status_code == 200
        elif action == "delete":
            assert live.call("delete").status_code == 202
        else:
            run_id = str(claimed[0])
            done = live.call("post", "/syncs/{run_id}/cancel", run_id=run_id)
            assert done.status_code == 200
        return Reply(html("Beta", "late"), 200, {"content-type": "text/html"})

    web.replies[live.url("/b")] = stop_mid_fetch
    worker.job(claimed).execute()
    assert set(pages(db, live)) == {live.url("/a")}
    assert db.get(SyncRun, claimed[0]).status == "cancelled"


def test_shutdown_returns_the_run_without_spending_an_attempt(live, worker):
    claimed = worker.claim()
    worker.job(claimed, stopping=lambda: True).execute()
    run = last(live)
    assert (run["status"], run["attempts"]) == ("queued", 0)
    assert worker.run() == 1 and last(live)["status"] == "succeeded"


def test_daily_scheduling_and_switches(live, worker, db, settings, web):
    worker.run()
    assert syncs.schedule_due(worker.engine, settings) == 0
    db.execute(update(Site).values(next_sync_at=identity.now() - timedelta(seconds=1)))
    db.commit()
    stop = threading.Event()
    paused = settings.model_copy(update={"scheduling_enabled": False})
    assert run_once(worker.engine, paused, web.fetcher(), stop) is False
    off = settings.model_copy(update={"crawl_enabled": False})
    assert run_once(worker.engine, off, web.fetcher(), stop) is False
    assert last(live)["trigger"] == "initial"
    assert run_once(worker.engine, settings, web.fetcher(), stop) is True
    assert (last(live)["trigger"], last(live)["status"]) == ("scheduled", "succeeded")
    assert syncs.schedule_due(worker.engine, settings) == 0
    assert len(pages(db, live)) == 2


def test_deleted_sites_are_cleaned_up(live, worker, db, settings, web):
    worker.run()
    live.call("delete")
    run_once(worker.engine, settings, web.fetcher(), threading.Event())
    db.expire_all()
    for model in (Site, Source, Page, Passage, EmbeddingTask, SyncRun):
        assert db.scalar(select(func.count()).select_from(model)) == 0, model
    assert live.call("get").status_code == 404


def test_removing_a_host_and_changing_origin_drop_content(live, worker, web, db):
    added = live.call("post", "/hosts", json={"host": "blog.example.com"}).json()
    extra = added["hosts"][1]
    live.verify(extra["id"])
    post = "https://blog.example.com/p"
    web.sitemap(live.url("/sitemap.xml"), [live.url("/a"), post])
    web.page(post, "Post", "A blog post.")
    worker.run()
    assert set(pages(db, live)) == {live.url("/a"), post}
    live.call("delete", "/hosts/{host_id}", host_id=extra["id"])
    assert set(pages(db, live)) == {live.url("/a")}
    live.call("patch", json={"origin": "https://moved.example.com"})
    assert pages(db, live) == {} and passages(db, live) == []


def test_database_refuses_cross_site_references(site, tenant, worker, web, db):
    first = site("one.example.com", workspace=tenant("One"))
    second = site("two.example.com", workspace=tenant("Two"))
    web.sitemap(first.url("/sitemap.xml"), [first.url("/a")])
    web.page(first.url("/a"), "A")
    worker.run()
    page = next(iter(pages(db, first).values()))
    for statement in (
        "UPDATE passages SET site_id = :other WHERE page_id = :page",
        "INSERT INTO sources (id, site_id, url, state, page_id) "
        "VALUES (gen_random_uuid(), :other, 'https://two.example.com/', 'indexed', :page)",
    ):
        with pytest.raises(IntegrityError):
            db.execute(text(statement), {"other": second.id, "page": page.id})
        db.rollback()


def test_a_new_extractor_rereads_every_page(live, worker, web, monkeypatch):
    web.page(live.url("/a"), "Alpha", "Alpha content.", etag='"v1"')
    worker.run()
    monkeypatch.setattr("app.ingest.EXTRACTOR_VERSION", 99)
    web.requests.clear()
    sync(live, worker)
    assert not any("if-none-match" in r.headers for r in web.requests)


def test_a_page_that_breaks_extraction_keeps_its_copy(live, worker, db, monkeypatch):
    worker.run()
    from app import ingest

    real = ingest.extract

    def fragile(body, headers, url):
        if url.endswith("/b"):
            raise RuntimeError("parser bug")
        return real(body, headers, url)

    monkeypatch.setattr("app.ingest.extract", fragile)
    run = sync(live, worker)
    assert (run["status"], run["counts"]["failed"]) == ("partial", 1)
    assert reasons(live)[live.url("/b")] == ("failed", "extraction_error")
    assert "harbours" in stored_text(db, live)


def test_long_non_ascii_rejected_urls_are_ignored(live, worker, web):
    web.sitemap(live.url("/sitemap.xml"), [live.url("/a"), "http://x.example/" + "é" * 1500])
    worker.run()
    assert last(live)["counts"]["discovered"] == 1
