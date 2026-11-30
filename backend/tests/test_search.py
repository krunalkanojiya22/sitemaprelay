import logging

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text, update

from app import embedder as embedder_worker
from app.embeddings import Embedder
from app.evaluate import evaluate
from app.main import create_app
from app.models import EmbeddingTask, Page, Passage, PassageEmbedding
from app.schema_state import BACKEND_DIR
from app.search import fuse
from tests.fakeweb import html
from tests.helpers import Api, error_code

SEARCH = "/api/public/sites/{site_key}/search"


@pytest.fixture
def corpus(site, web, worker):
    """A synced site with the given pages: {path: (title, text[, head])}."""

    def make(pages=None, host="docs.example.com", workspace=None):
        s = site(host, workspace=workspace)
        pages = pages or {
            "/cars": ("Automobile care", "Washing your automobile weekly."),
            "/bread": ("Sourdough notes", "Baking a loaf at home."),
            "/harbour": ("Harbour guide", "Where the ships dock."),
        }
        web.sitemap(s.url("/sitemap.xml"), [s.url(p) for p in pages])
        for path, (title, words, *head) in pages.items():
            web.page(s.url(path), title, words, head=head[0] if head else "")
        worker.run()
        s.key = s.detail()["site"]["site_key"]
        return s

    return make


@pytest.fixture
def public(app):
    anonymous = Api(app)

    def search(site, q, **query):
        return anonymous.call("get", SEARCH, site_key=site.key, query={"q": q, **query})

    return search


def urls(response):
    assert response.status_code == 200, response.text
    return [r["url"] for r in response.json()["results"]]


# --- keyword search ---------------------------------------------------------


def test_exact_terms_without_a_session(corpus, public):
    s = corpus()
    response = public(s, "sourdough")
    body = response.json()
    assert urls(response) == [s.url("/bread")]
    assert (body["mode"], body["index_status"]) == ("keyword", "ready")
    assert body["site_origin"] == s.origin
    result = body["results"][0]
    assert result["title"] == "Sourdough notes" and "loaf" in result["excerpt"]
    assert "\x01" not in result["excerpt"] and "<b>" not in result["excerpt"]
    assert response.headers["cache-control"] == "no-store"


def test_terms_may_span_title_headings_and_passages(corpus, public):
    s = corpus({"/a": ("Kettle", "Descaling with vinegar.")})
    for query in ("kettle vinegar", "details descaling", "kettle details"):
        assert urls(public(s, query)) == [s.url("/a")], query


def test_title_matches_outrank_body_matches_and_ties_are_stable(corpus, public):
    s = corpus(
        {
            "/body": ("Other", "A walrus appears here."),
            "/title": ("Walrus", "Facts about the animal."),
            "/z": ("Same", "Identical otter text."),
            "/m": ("Same", "Identical otter text."),
        }
    )
    assert urls(public(s, "walrus"))[0] == s.url("/title")
    assert urls(public(s, "otter")) == [s.url("/m"), s.url("/z")]


def test_one_result_per_page_however_many_passages_match(corpus, public, db):
    s = corpus({"/long": ("Long", "Repeated pelican sentence. " * 150)})
    assert db.scalar(select(func.count()).select_from(Passage)) > 2
    assert urls(public(s, "pelican")) == [s.url("/long")]


def test_limit(corpus, public):
    s = corpus({f"/{i}": (f"Page {i}", "Common heron text.") for i in range(25)})
    assert len(urls(public(s, "heron"))) == 10
    assert len(urls(public(s, "heron", limit=20))) == 20


@pytest.mark.parametrize(
    "query",
    [
        {"q": ""},
        {"q": "   "},
        {"q": "x" * 257},
        {"q": "\x00"},
        {"q": "a", "limit": 21},
        {"q": "a", "limit": 0},
        {},
    ],
)
def test_invalid_queries(corpus, app, query):
    s = corpus()
    response = Api(app).call("get", SEARCH, site_key=s.key, query=query)
    assert response.status_code == 422 and error_code(response) == "validation_error"


def test_query_is_trimmed_and_bounded(corpus, public):
    s = corpus()
    assert public(s, "  " + "x" * 256 + "  ").status_code == 200
    assert public(s, "sourd\x00ough").json()["query"] == "sourdough"


@pytest.mark.parametrize("query", ["zeppelin", "the of and", "'; select 1; --", '" or '])
def test_no_results(corpus, public, query):
    assert urls(public(corpus(), query)) == []


def test_excerpt_restrictions(corpus, public):
    s = corpus(
        {
            "/none": (
                "Quiet",
                "Secretive badger text.",
                '<meta name="robots" content="nosnippet">',
            ),
            "/short": (
                "Brief",
                "Talkative badger text that goes on and on.",
                '<meta name="robots" content="max-snippet:20">',
            ),
        }
    )
    found = {r["url"]: r["excerpt"] for r in public(s, "badger").json()["results"]}
    assert found[s.url("/none")] is None
    assert 0 < len(found[s.url("/short")]) <= 20


def test_text_is_returned_as_text(corpus, public):
    s = corpus({"/x": ("Tags &lt;script&gt;", "Use &lt;img src=x&gt; with a lemur.")})
    result = public(s, "lemur").json()["results"][0]
    assert result["title"] == "Tags <script>" and len(result["excerpt"]) <= 300


def test_only_active_sites_answer(corpus, public, app):
    s = corpus()
    unknown = Api(app).call("get", SEARCH, site_key="sk_nope", query={"q": "a"})
    assert unknown.status_code == 404
    s.call("post", "/disable")
    assert public(s, "sourdough").json() == unknown.json()
    s.call("post", "/enable")
    assert urls(public(s, "sourdough"))
    s.call("delete")
    assert public(s, "sourdough").status_code == 404


def test_pending_site_is_not_searchable(site, public):
    s = site(verify=False)
    s.key = s.detail()["site"]["site_key"]
    assert public(s, "anything").status_code == 404


def test_first_index_and_empty_states(site, public):
    s = site()
    s.key = s.detail()["site"]["site_key"]
    assert public(s, "a").json()["index_status"] == "indexing"
    s.call("post", "/syncs/{run_id}/cancel", run_id=s.detail()["latest_sync"]["id"])
    assert public(s, "a").json()["index_status"] == "empty"


def test_two_sites_never_share_results(corpus, public, tenant, embed):
    first = corpus({"/a": ("Apricot", "Orchard automobile.")}, "one.example.com", tenant("One"))
    second = corpus({"/b": ("Basalt", "Quarry automobile.")}, "two.example.com", tenant("Two"))
    embed()
    for query in ("automobile", "vehicle", "orchard", "quarry"):
        assert all(u.startswith(first.origin) for u in urls(public(first, query)))
        assert all(u.startswith(second.origin) for u in urls(public(second, query)))
    assert urls(public(second, "apricot")) == []


def test_rate_limits_per_caller_and_per_site(corpus, settings, db):
    s = corpus()

    def codes(**limits):
        db.execute(text("DELETE FROM auth_attempts"))
        db.commit()
        client = Api(create_app(settings.model_copy(update=limits)))
        return [
            client.call("get", SEARCH, site_key=s.key, query={"q": "bread"}).status_code
            for _ in range(3)
        ]

    assert codes(search_limit_per_caller=2) == [200, 200, 429]
    assert codes(search_limit_per_site=2) == [200, 200, 429]


def test_queries_are_not_logged_or_stored(corpus, public, caplog, db):
    s = corpus()
    caplog.set_level(logging.INFO)
    public(s, "confidentialterm")
    ours = [r.getMessage() for r in caplog.records if r.name.startswith("sitemaprelay")]
    assert ours and not any("confidentialterm" in m for m in ours)
    stored = db.execute(text("SELECT row_to_json(s)::text FROM search_stats s")).scalars().all()
    assert stored and "confidentialterm" not in " ".join(stored)


# --- semantic retrieval -----------------------------------------------------


def test_hybrid_finds_a_paraphrase_keyword_search_misses(corpus, public, embed, ollama):
    s = corpus()
    assert urls(public(s, "vehicle")) == []
    assert embed() == s.detail()["search"]["passages"]
    response = public(s, "vehicle")
    assert response.json()["mode"] == "hybrid"
    assert urls(response) == [s.url("/cars")]
    assert "automobile" in response.json()["results"][0]["excerpt"].lower()
    assert ollama.inputs[0].startswith("search_document: ")
    assert ollama.inputs[-1] == "search_query: vehicle"


def test_unrelated_queries_stay_empty_in_hybrid_mode(corpus, public, embed):
    s = corpus()
    embed()
    response = public(s, "quantum chromodynamics")
    assert response.json()["mode"] == "hybrid" and urls(response) == []


def test_keyword_and_semantic_ranks_are_fused():
    scores = fuse(["a", "b"], ["b", "c"])
    assert sorted(scores, key=scores.get, reverse=True) == ["b", "a", "c"]


@pytest.mark.parametrize(
    "failure",
    [
        {"failure": httpx.ConnectError("down")},
        {"failure": httpx.ReadTimeout("slow")},
        {"revision": "another"},
        {"installed": False},
    ],
    ids=["down", "timeout", "wrong-revision", "missing"],
)
def test_search_survives_model_failure_and_recovers(corpus, app, settings, embed, ollama, failure):
    s = corpus()
    embed()
    app.state.embedder = Embedder(settings, ollama.transport)
    client = Api(app)

    def run(q):
        return client.call("get", SEARCH, site_key=s.key, query={"q": q})

    vars(ollama).update(failure)
    response = run("sourdough")
    assert response.json()["mode"] == "keyword" and urls(response) == [s.url("/bread")]
    assert s.detail()["search"]["fallbacks"] == 1
    ollama.failure, ollama.revision, ollama.installed = None, "rev-1", True
    assert run("vehicle").json()["mode"] == "hybrid"


def test_a_failing_model_is_skipped_for_a_while(corpus, app, settings, embed):
    s = corpus()
    embed()
    calls = []

    def failing(request):
        calls.append(request)
        raise httpx.ConnectError("down")

    patient = settings.model_copy(update={"model_retry_seconds": 60})
    app.state.embedder = Embedder(patient, httpx.MockTransport(failing))
    client = Api(app)
    for _ in range(3):
        client.call("get", SEARCH, site_key=s.key, query={"q": "bread"})
    assert len(calls) == 1


def test_hybrid_can_be_switched_off(corpus, settings, embed):
    s = corpus()
    embed()
    app = create_app(settings.model_copy(update={"hybrid_enabled": False}))
    response = Api(app).call("get", SEARCH, site_key=s.key, query={"q": "vehicle"})
    assert response.json()["mode"] == "keyword" and response.json()["results"] == []


def test_partial_coverage_keeps_every_keyword_result(corpus, public, settings, ollama, clean):
    s = corpus()
    small = settings.model_copy(update={"embedding_batch_size": 1})
    embedder_worker.run_once(clean, small, Embedder(small, ollama.transport))
    info = s.detail()["search"]
    assert info["embedded_passages"] == 1 < info["passages"]
    for query, path in (("sourdough", "/bread"), ("harbour", "/harbour")):
        assert s.url(path) in urls(public(s, query))


def test_changed_content_never_surfaces_through_old_vectors(corpus, public, embed, web, worker):
    s = corpus({"/page": ("Weekend", "Washing your automobile weekly.")})
    embed()
    assert urls(public(s, "vehicle")) == [s.url("/page")]
    web.page(s.url("/page"), "Weekend", "Baking a loaf at home.")
    s.call("post", "/syncs")
    worker.run()
    assert urls(public(s, "vehicle")) == []  # before the new text is embedded
    assert embed()
    assert urls(public(s, "vehicle")) == []
    assert urls(public(s, "bread")) == [s.url("/page")]


def test_title_changes_requeue_and_hide_old_vectors(corpus, embed, web, worker, db):
    s = corpus({"/page": ("Heading", "Steady text.")})
    embed()
    ids = set(db.scalars(select(Passage.id)))
    renamed = html("Heading", "Steady text.").replace(
        b"<title>Heading</title>", b"<title>Renamed</title>"
    )
    web.put(s.url("/page"), renamed, content_type="text/html")
    s.call("post", "/syncs")
    worker.run()
    db.expire_all()
    assert set(db.scalars(select(Passage.id))) == ids  # the same passages
    assert s.detail()["search"]["embedded_passages"] == 0
    assert embed() == len(ids)
    assert s.detail()["search"]["embedded_passages"] == len(ids)


def test_stale_embedding_writes_are_rejected(corpus, ollama, clean, settings, db):
    corpus({"/page": ("T", "Original words.")})

    def edit_during_embedding():
        with clean.begin() as conn:
            conn.execute(text("UPDATE passages SET embed_hash = 'changed'"))

    ollama.on_embed = edit_during_embedding
    assert embedder_worker.run_once(clean, settings, Embedder(settings, ollama.transport)) == 0
    assert db.scalar(select(func.count()).select_from(PassageEmbedding)) == 0
    assert db.scalar(select(func.count()).select_from(EmbeddingTask))


def test_one_bad_passage_does_not_block_the_queue(corpus, ollama, clean, settings, db):
    corpus()
    ollama.reject = "Sourdough"
    embedder = Embedder(settings, ollama.transport)
    for _ in range(embedder_worker.MAX_ATTEMPTS + 2):
        embedder_worker.run_once(clean, settings, embedder)
    done = db.scalar(select(func.count()).select_from(PassageEmbedding))
    stuck = db.scalars(select(EmbeddingTask.attempts)).all()
    assert done and stuck and set(stuck) == {embedder_worker.MAX_ATTEMPTS}


def test_backfill_queues_missing_and_outdated_vectors(corpus, embed, clean, settings, db):
    corpus()
    db.execute(text("TRUNCATE embedding_tasks"))
    db.commit()
    total = db.scalar(select(func.count()).select_from(Passage))
    assert embedder_worker.backfill(clean, settings) == total
    assert embedder_worker.backfill(clean, settings) == 0
    embed()
    assert embedder_worker.backfill(clean, settings) == 0
    db.execute(update(PassageEmbedding).values(revision="older"))
    db.commit()
    assert embedder_worker.backfill(clean, settings) == total


def test_upgrade_backfills_existing_pages(corpus, public, db):
    """Pages indexed before this migration become searchable and embeddable by it."""
    s = corpus()
    before = set(db.scalars(select(Passage.embed_hash)))
    db.close()
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    command.downgrade(config, "0003_sites")
    command.upgrade(config, "head")
    assert urls(public(s, "harbour ships")) == [s.url("/harbour")]
    assert set(db.scalars(select(Passage.embed_hash))) == before
    assert db.scalar(select(func.count()).select_from(Page)) == 3


def test_site_detail_reports_search_activity(corpus, public, embed):
    s = corpus()
    public(s, "bread")
    embed()
    public(s, "bread")
    info = s.detail()["search"]
    assert (info["keyword_searches"], info["hybrid_searches"], info["fallbacks"]) == (1, 1, 1)


def test_evaluation_compares_the_two_modes(corpus, embed, db, settings, ollama):
    s = corpus()
    embed()
    queries = [
        {"q": "sourdough", "type": "exact", "expected": [s.url("/bread")]},
        {"q": "vehicle", "type": "natural", "expected": [s.url("/cars")]},
        {"q": "chromodynamics", "type": "empty", "expected": []},
    ]
    report = evaluate(db, settings, Embedder(settings, ollama.transport), s.key, queries)
    assert report["summary"]["all/natural"] == {"queries": 1, "keyword": 0, "hybrid": 1}
    assert report["summary"]["all/empty"] == {"queries": 1, "keyword": 1, "hybrid": 1}
    assert report["paraphrase_wins"] == ["vehicle"] and report["hybrid_regressions"] == []
