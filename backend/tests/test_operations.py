"""Operational surface: readiness detail, metrics, and what the logs may contain."""

import logging

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app import metrics
from app.embeddings import Embedder
from app.main import create_app
from tests.contract import validate_response
from tests.helpers import Api

TOKEN = "t" * 40
SECRET_QUERY = "zebra-confidential-plan"
SEARCH = "/api/public/sites/{site_key}/search"


@pytest.fixture
def metered(clean, settings, web, ollama):
    application = create_app(settings.model_copy(update={"metrics_token": TOKEN}))
    application.state.txt_lookup = web.txt_lookup
    application.state.embedder = Embedder(settings, ollama.transport)
    application.state.fetcher = web.fetcher()
    return application


@pytest.fixture
def indexed(site, web, worker):
    s = site("docs.example.com")
    web.sitemap(s.url("/sitemap.xml"), [s.url("/bread")])
    web.page(s.url("/bread"), "Sourdough notes", "Baking a loaf at home.")
    worker.run()
    s.key = s.detail()["site"]["site_key"]
    return s


def scrape(app, token=TOKEN):
    headers = {"authorization": f"Bearer {token}"} if token else {}
    return TestClient(app).get("/metrics", headers=headers)


def test_metrics_do_not_exist_without_a_token(app):
    response = TestClient(app).get("/metrics", headers={"authorization": "Bearer anything"})
    assert response.status_code == 404
    validate_response("get", "/metrics", response)


def test_metrics_require_the_token(metered):
    for token in (None, "wrong", TOKEN[:-1]):
        response = scrape(metered, token)
        assert response.status_code == 401, token
        validate_response("get", "/metrics", response)


def test_metrics_cover_requests_queues_and_fallbacks(metered, indexed, ollama):
    public = Api(metered)
    public.call("get", SEARCH, site_key=indexed.key, query={"q": "sourdough"})
    body = scrape(metered).text
    for name in (
        "sitemaprelay_http_requests_total",
        "sitemaprelay_http_request_duration_seconds_bucket",
        "sitemaprelay_sync_queue_oldest_age_seconds",
        "sitemaprelay_sync_retried_runs_24h",
        "sitemaprelay_site_oldest_successful_sync_age_seconds",
        "sitemaprelay_embedding_queue_depth 2",  # the page has two passages
        "sitemaprelay_embedding_queue_oldest_age_seconds",
        "sitemaprelay_database_up 1",
        "sitemaprelay_model_up 1",
    ):
        assert name in body, name
    assert 'route="/api/public/sites/{site_key}/search",method="GET",status="2xx"} 1' in body
    # Indexed before any embedding ran, so this search had no vectors to use.
    assert 'sitemaprelay_searches_total{mode="keyword",fallback="not_indexed"} 1' in body


def test_fallback_volume_names_the_reason(metered, indexed, embed, ollama):
    embed()
    ollama.failure = httpx.ConnectError("model down")
    Api(metered).call("get", SEARCH, site_key=indexed.key, query={"q": "sourdough"})
    body = scrape(metered).text
    assert 'sitemaprelay_searches_total{mode="keyword",fallback="unavailable"} 1' in body
    assert "sitemaprelay_embedding_queue_depth 0" in body


def test_metrics_never_contain_queries_site_keys_or_hosts(metered, indexed):
    Api(metered).call("get", SEARCH, site_key=indexed.key, query={"q": SECRET_QUERY})
    body = scrape(metered).text
    for private in (SECRET_QUERY, indexed.key, "docs.example.com", TOKEN):
        assert private not in body, private


def test_metrics_report_a_database_outage_instead_of_failing():
    engine = create_engine(
        "postgresql+psycopg://x:x@127.0.0.1:1/x_test", connect_args={"connect_timeout": 1}
    )
    text = metrics.render(metrics.RequestStats(), engine, "unavailable")
    assert "sitemaprelay_database_up 0" in text and "sitemaprelay_model_up 0" in text


def test_readiness_reports_the_model_without_depending_on_it(app):
    ok = TestClient(app).get("/readyz")
    assert ok.status_code == 200 and ok.json()["checks"]["model"] == "ok"
    validate_response("get", "/readyz", ok)


def test_model_outage_is_visible_but_service_stays_ready(clean, settings, web, ollama):
    ollama.failure = httpx.ConnectError("model down")
    application = create_app(settings)
    application.state.embedder = Embedder(settings, ollama.transport)
    response = TestClient(application).get("/readyz")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": "ok", "schema": "ok", "model": "unavailable"},
    }
    validate_response("get", "/readyz", response)


def test_readiness_names_a_model_revision_problem(clean, settings, web, ollama):
    ollama.revision = "someone-elses-build"
    application = create_app(settings)
    application.state.embedder = Embedder(settings, ollama.transport)
    assert TestClient(application).get("/readyz").json()["checks"]["model"] == "revision_mismatch"


def test_readiness_marks_a_disabled_model(clean, settings, web, ollama):
    off = settings.model_copy(update={"hybrid_enabled": False})
    application = create_app(off)
    application.state.embedder = Embedder(off, ollama.transport)
    assert TestClient(application).get("/readyz").json()["checks"]["model"] == "disabled"


def test_request_logs_hold_no_queries_keys_or_tokens(metered, indexed, caplog):
    caplog.set_level(logging.DEBUG)
    public = Api(metered)
    public.call("get", SEARCH, site_key=indexed.key, query={"q": SECRET_QUERY})
    public.call("get", "/api/auth/session")
    scrape(metered)
    # The test client's own httpx logger prints URLs; only the server's loggers matter.
    server = [r for r in caplog.records if r.name.startswith("sitemaprelay")]
    logged = "\n".join(record.getMessage() for record in server)
    assert "/api/public/sites/{site_key}/search" in logged
    for private in (SECRET_QUERY, indexed.key, TOKEN):
        assert private not in logged, private


def test_readiness_notices_an_outage_even_after_a_recent_success(
    clean, settings, web, ollama, monkeypatch
):
    monkeypatch.setattr("app.embeddings.PROBE_TTL_SECONDS", 0)
    application = create_app(settings)
    application.state.embedder = Embedder(settings, ollama.transport)
    client = TestClient(application)
    assert client.get("/readyz").json()["checks"]["model"] == "ok"
    # The revision check passed a moment ago and is cached for a minute; readiness must not
    # trust that cache.
    ollama.failure = httpx.ConnectError("model down")
    assert client.get("/readyz").json()["checks"]["model"] == "unavailable"


def test_benchmark_runs_do_not_count_as_visitor_searches(indexed, embed, db, settings, ollama):
    from sqlalchemy import text

    from app.evaluate import evaluate

    embed()
    queries = [{"q": "sourdough", "type": "exact", "expected": [indexed.url("/bread")]}]
    evaluate(db, settings, Embedder(settings, ollama.transport), indexed.key, queries)
    assert db.execute(text("SELECT count(*) FROM search_stats")).scalar() == 0
