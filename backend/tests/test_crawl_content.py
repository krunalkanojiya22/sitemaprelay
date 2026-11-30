import gzip

import httpx
import pytest

from app.crawl.extract import MAX_PASSAGE, Excluded, extract
from app.crawl.robots import load_robots
from app.crawl.sitemap import Limits, SitemapError, discover, parse_sitemap
from tests.fakeweb import FakeWeb, html

ORIGIN = "https://example.com"
HOSTS = {"example.com"}


def run_discovery(web, configured=None, **limits):
    fetcher = web.fetcher()
    robots = load_robots(fetcher, "example.com", HOSTS)
    return discover(fetcher, ORIGIN, configured, HOSTS, robots, Limits(**limits), lambda host: None)


def pages(*names):
    return [f"{ORIGIN}/{n}" for n in names]


def test_default_location_and_robots_declaration():
    web = FakeWeb()
    web.sitemap(f"{ORIGIN}/sitemap.xml", pages("a"))
    assert run_discovery(web).urls == pages("a")
    web.put(f"{ORIGIN}/robots.txt", f"Sitemap: {ORIGIN}/other.xml".encode())
    web.sitemap(f"{ORIGIN}/other.xml", pages("b"))
    assert run_discovery(web).urls == pages("b")


def test_configured_sitemap_wins():
    web = FakeWeb()
    web.put(f"{ORIGIN}/robots.txt", f"Sitemap: {ORIGIN}/other.xml".encode())
    web.sitemap(f"{ORIGIN}/mine.xml", pages("c"))
    assert run_discovery(web, f"{ORIGIN}/mine.xml").urls == pages("c")
    assert web.fetched(f"{ORIGIN}/other.xml") == 0


def test_nested_and_compressed_sitemaps():
    web = FakeWeb()
    web.sitemap(f"{ORIGIN}/sitemap.xml", pages("i.xml", "z.xml.gz"), index=True)
    web.sitemap(f"{ORIGIN}/i.xml", pages("n.xml"), index=True)
    web.sitemap(f"{ORIGIN}/n.xml", pages("a", "a#x", "b"))
    web.sitemap(f"{ORIGIN}/z.xml.gz", pages("c"), zipped=True)
    found = run_discovery(web)
    assert found.complete and sorted(found.urls) == pages("a", "b", "c")


def test_out_of_scope_entries_are_reported_not_fetched():
    web = FakeWeb()
    web.sitemap(
        f"{ORIGIN}/sitemap.xml",
        [*pages("a"), "https://evil.example/x", "http://example.com/y", "mailto:a@b.c"],
    )
    found = run_discovery(web)
    assert found.complete and found.urls == pages("a")
    assert found.rejected == ["https://evil.example/x", "http://example.com/y"]


@pytest.mark.parametrize(
    "child,code",
    [
        (None, "sitemap_unreachable"),
        (b"<html></html>", "sitemap_invalid"),
        (b"<urlset", "sitemap_invalid"),
    ],
)
def test_a_broken_child_makes_discovery_incomplete(child, code):
    web = FakeWeb()
    web.sitemap(f"{ORIGIN}/sitemap.xml", pages("ok.xml", "bad.xml"), index=True)
    web.sitemap(f"{ORIGIN}/ok.xml", pages("a"))
    if child is not None:
        web.put(f"{ORIGIN}/bad.xml", child)
    found = run_discovery(web)
    assert (found.urls, found.complete, found.code) == (pages("a"), False, code)


def test_child_on_an_unverified_host_is_not_fetched():
    web = FakeWeb()
    web.sitemap(f"{ORIGIN}/sitemap.xml", ["https://evil.example/s.xml"], index=True)
    found = run_discovery(web)
    assert found.code == "sitemap_out_of_scope"
    assert web.fetched("https://evil.example/s.xml") == 0


def test_limits_and_loops():
    web = FakeWeb()
    web.sitemap(f"{ORIGIN}/sitemap.xml", pages("a", "b", "c"))
    found = run_discovery(web, max_urls=2)
    assert (len(found.urls), found.code) == (2, "url_limit")
    web.sitemap(f"{ORIGIN}/sitemap.xml", pages("sitemap.xml", "1.xml"), index=True)
    web.sitemap(f"{ORIGIN}/1.xml", pages("2.xml"), index=True)
    web.sitemap(f"{ORIGIN}/2.xml", pages("a"))
    assert run_discovery(web, max_depth=1).code == "sitemap_depth"
    assert run_discovery(web).urls == pages("a")
    assert run_discovery(web, max_sitemaps=2).code == "sitemap_limit"


@pytest.mark.parametrize("status", [500, 429])
def test_unreadable_robots_stops_discovery(status):
    web = FakeWeb()
    web.put(f"{ORIGIN}/robots.txt", status=status)
    web.sitemap(f"{ORIGIN}/sitemap.xml", pages("a"))
    found = run_discovery(web)
    assert (found.read, found.code) == (0, "robots_unavailable")


def test_rate_limited_and_unreachable_sitemap():
    web = FakeWeb()
    web.put(f"{ORIGIN}/sitemap.xml", status=429)
    assert run_discovery(web).code == "sitemap_unreachable"
    web.replies[f"{ORIGIN}/sitemap.xml"] = httpx.ReadTimeout("slow")
    assert run_discovery(web).read == 0


@pytest.mark.parametrize(
    "body",
    [
        b'<!DOCTYPE urlset [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
        b"<urlset><url><loc>&x;</loc></url></urlset>",
        b'<!DOCTYPE urlset [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;">]>'
        b"<urlset><url><loc>&b;</loc></url></urlset>",
        gzip.compress(b" " * 2_000_000),
        gzip.compress(b"<urlset></urlset>")[:-6],
    ],
    ids=["external-entity", "entity-expansion", "gzip-bomb", "truncated-gzip"],
)
def test_hostile_sitemaps(body):
    with pytest.raises(SitemapError):
        parse_sitemap(body, 1_000_000)


def read(body: bytes, url=f"{ORIGIN}/p", **headers):
    named = {"content-type": "text/html; charset=utf-8"}
    named.update({k.replace("_", "-"): v for k, v in headers.items()})
    return extract(body, httpx.Headers(named), url)


def test_extracts_title_headings_and_bounded_passages():
    long = "A sentence about indexing that repeats. " * 200
    document, canonical = read(html("Guide", long))
    assert document.title == "Guide" and "Details" in document.headings
    assert canonical is None and document.snippet_limit is None
    assert all(len(p.text) <= MAX_PASSAGE for p in document.passages)
    assert any(p.heading == "Details" for p in document.passages)


def test_encodings():
    body = html("Café", "Crème brûlée recipe.").decode()
    document, _ = read(body.encode("latin-1"), content_type="text/html; charset=latin-1")
    assert document.title == "Café" and "brûlée" in document.passages[0].text
    document, _ = read(body.encode(), content_type="text/html")
    assert document.title == "Café"


@pytest.mark.parametrize(
    "head",
    [
        '<meta name="robots" content="noindex, follow">',
        '<meta name="ROBOTS" content="none">',
        '<meta name="sitemaprelaybot" content="noindex">',
    ],
)
def test_noindex_meta(head):
    with pytest.raises(Excluded, match="noindex"):
        read(html("x", "y", head=head))


@pytest.mark.parametrize(
    "value,excluded",
    [("noindex", True), ("sitemaprelaybot: noindex", True), ("otherbot: noindex", False)],
)
def test_noindex_header(value, excluded):
    if excluded:
        with pytest.raises(Excluded):
            read(html("x", "y"), x_robots_tag=value)
    else:
        read(html("x", "y"), x_robots_tag=value)


def test_excerpt_restrictions():
    head = '<meta name="robots" content="max-snippet:80">'
    assert read(html("x", "y", head=head))[0].snippet_limit == 80
    assert read(html("x", "y", head=head), x_robots_tag="nosnippet")[0].snippet_limit == 0
    hidden = read(html("x", "y", body="<div data-nosnippet>classified phrase</div>"))[0]
    assert "classified" not in str(hidden.as_json())


def test_canonical_and_content_rules():
    head = '<link rel="canonical" href="/main">'
    assert read(html("x", "y", head=head))[1] == f"{ORIGIN}/main"
    linked = read(html("x", "y"), link=f'<{ORIGIN}/other>; rel="canonical"')[1]
    assert linked == f"{ORIGIN}/other"
    with pytest.raises(Excluded, match="canonical_out_of_scope"):
        read(html("x", "y", head='<link rel="canonical" href="http://example.com/">'))
    with pytest.raises(Excluded, match="not_html"):
        read(b"%PDF", content_type="application/pdf")
    for empty in (b"", b"<html><body></body></html>"):
        with pytest.raises(Excluded, match="no_content"):
            read(empty)
