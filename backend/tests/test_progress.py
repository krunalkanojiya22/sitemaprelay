"""Dashboard progress: stages, counts, embedding rate and time estimate, health, isolation."""

from sqlalchemy import delete, text

from app.models import PassageEmbedding
from tests.helpers import error_code

OVERVIEW = "/api/workspaces/{workspace_id}/overview"
PAGES = {f"/p{i}": (f"Page {i}", f"Words about topic {i}.") for i in range(6)}


def make_site(site, web, worker, host="docs.example.com", workspace=None):
    s = site(host, workspace=workspace)
    web.sitemap(s.url("/sitemap.xml"), [s.url(p) for p in PAGES])
    for path, (title, words) in PAGES.items():
        web.page(s.url(path), title, words)
    worker.run()
    return s


def overview(s, client=None):
    response = (client or s.workspace.owner).call("get", OVERVIEW, workspace_id=s.workspace.id)
    assert response.status_code == 200, response.text
    return response.json()


def row(data, s):
    return next(r for r in data["sites"] if r["site"]["id"] == s.id)


def lose_vectors(conn, s, count, age):
    """Return `count` of the site's passages to the embedding queue, queued `age` ago."""
    victims = [
        r[0]
        for r in conn.execute(
            text("SELECT id FROM passages WHERE site_id = :s ORDER BY id LIMIT :n"),
            {"s": s.id, "n": count},
        )
    ]
    conn.execute(delete(PassageEmbedding).where(PassageEmbedding.passage_id.in_(victims)))
    conn.execute(
        text(
            "INSERT INTO embedding_tasks (site_id, passage_id, attempts, created_at) "
            f"VALUES (:s, :p, 0, now() - interval '{age}')"
        ),
        [{"s": s.id, "p": p} for p in victims],
    )


def test_a_site_that_is_not_verified_has_not_started(site):
    s = site("docs.example.com", verify=False)
    summary = row(overview(s), s)
    assert summary["progress"]["stage"] == "not_started"
    assert (summary["health"], summary["page_count"]) == ("inactive", 0)
    assert summary["installation"] == "not_checked"
    assert summary["progress"]["crawl"] == {"done": 0, "total": 0}


def test_a_queued_sync_is_reported_before_the_worker_takes_it(site):
    s = site("docs.example.com")
    summary = row(overview(s), s)
    assert (summary["progress"]["stage"], summary["health"]) == ("queued", "working")


def test_pages_waiting_for_vectors_show_the_embedding_stage(site, web, worker, embed):
    s = make_site(site, web, worker)
    summary = row(overview(s), s)
    progress = summary["progress"]
    assert progress["stage"] == "embedding" and summary["health"] == "working"
    assert progress["crawl"] == {"done": 6, "total": 6}
    embedding = progress["embedding"]
    assert embedding["done"] == 0 and embedding["total"] > 0
    assert embedding["per_second"] is None and embedding["eta_seconds"] is None
    assert s.detail()["progress"] == progress

    embed()
    done = row(overview(s), s)
    assert done["progress"]["stage"] == "ready" and done["health"] == "ok"
    embedding = done["progress"]["embedding"]
    assert embedding["done"] == embedding["total"] > 0
    assert overview(s)["totals"]["embedded_passages"] == embedding["total"]


def test_embedding_rate_gives_a_time_estimate(site, web, worker, embed, clean):
    s = make_site(site, web, worker)
    embed()
    with clean.begin() as conn:
        lose_vectors(conn, s, 2, "0 seconds")
    progress = row(overview(s), s)["progress"]
    assert progress["stage"] == "embedding"
    embedding = progress["embedding"]
    assert embedding["done"] == embedding["total"] - 2
    assert embedding["per_second"] and embedding["per_second"] > 0
    assert abs(embedding["eta_seconds"] - round(2 / embedding["per_second"])) <= 1


def test_estimate_counts_work_queued_ahead_of_this_site(site, web, worker, embed, clean):
    first = make_site(site, web, worker, "first.example.com")
    second = make_site(site, web, worker, "second.example.com")
    embed()
    with clean.begin() as conn:
        lose_vectors(conn, first, 3, "2 minutes")
        lose_vectors(conn, second, 3, "1 minute")
    alone = row(overview(first), first)["progress"]["embedding"]
    behind = row(overview(second), second)["progress"]["embedding"]
    # The second site waits for the first site's 3 passages as well as its own 3.
    assert behind["eta_seconds"] > alone["eta_seconds"]
    assert abs(behind["eta_seconds"] / alone["eta_seconds"] - 2) < 0.3


def test_a_failed_sync_needs_attention(site, web, worker, embed, clean):
    s = make_site(site, web, worker)
    embed()
    with clean.begin() as conn:
        conn.execute(text("UPDATE sync_runs SET status = 'failed', failure_code = 'x'"))
    summary = row(overview(s), s)
    assert (summary["health"], summary["latest_sync"]["status"]) == ("attention", "failed")


def test_a_failed_installation_check_needs_attention(site, web, worker, embed, clean):
    s = make_site(site, web, worker)
    embed()
    with clean.begin() as conn:
        conn.execute(
            text(
                "UPDATE sites SET install_checked_at = now(), "
                'install_report = \'[{"check": "tags", "passed": false, "message": "x"}]\''
            )
        )
    summary = row(overview(s), s)
    assert (summary["health"], summary["installation"]) == ("attention", "failed")
    assert s.detail()["installation"] == "failed"


def test_a_disabled_site_is_inactive(site, web, worker, embed):
    s = make_site(site, web, worker)
    embed()
    assert s.call("post", "/disable").status_code == 200
    summary = row(overview(s), s)
    assert (summary["progress"]["stage"], summary["health"]) == ("disabled", "inactive")


def test_totals_add_up_and_exclude_deleted_sites(site, web, worker, embed, clean):
    a = make_site(site, web, worker, "a.example.com")
    b = make_site(site, web, worker, "b.example.com", workspace=a.workspace)
    embed()
    with clean.begin() as conn:
        passages = conn.execute(text("SELECT count(*) FROM passages")).scalar()
    totals = overview(a)["totals"]
    assert (totals["sites"], totals["active_sites"], totals["pages"]) == (2, 2, 12)
    assert totals["passages"] == totals["embedded_passages"] == passages
    assert b.call("delete").status_code == 202
    assert overview(a)["totals"]["sites"] == 1


def test_overview_never_shows_another_workspace(site, web, worker):
    mine = make_site(site, web, worker, "mine.example.com")
    theirs = make_site(site, web, worker, "theirs.example.com")
    assert [r["site"]["id"] for r in overview(mine)["sites"]] == [mine.id]
    refused = theirs.workspace.owner.call("get", OVERVIEW, workspace_id=mine.workspace.id)
    assert refused.status_code == 404 and error_code(refused) == "not_found"
    assert theirs.id not in refused.text


def test_overview_requires_sign_in(site, api):
    s = site("docs.example.com")
    assert api().call("get", OVERVIEW, workspace_id=s.workspace.id).status_code == 401
