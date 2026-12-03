"""Markdown search, install snippets, diagnostics and documentation."""

import html as html_text
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from markdown_it import MarkdownIt

from app import install
from app.main import create_app
from app.markdown import escape
from tests.fakeweb import Reply
from tests.helpers import Api

AGENT = "/api/public/sites/{site_key}/agent-search"
INSTALL = "/installation"
HOSTILE = (
    "# Heading [x](https://evil.example) ![i](https://evil.example/p) <script>a</script> "
    "`code` ```fence``` > quote - list | table & &amp; <https://evil.example> *em* __b__"
)


def links(markdown: str) -> list[str]:
    tokens = MarkdownIt("commonmark").parse(markdown)
    found = []
    for token in tokens:
        for child in token.children or []:
            assert child.type not in ("image", "html_inline", "code_inline")
            if child.type == "link_open":
                found.append(child.attrs["href"])
        assert token.type not in ("html_block", "fence", "code_block", "bullet_list")
    return found


@pytest.mark.parametrize("text", [HOSTILE, "1. one\n2. two", "---\n===", "\\", "a\x00b\u2028c"])
def test_escaped_text_adds_no_markdown_structure(text):
    rendered = escape(text)
    assert "\n" not in rendered
    for line in (f"> {rendered}", f"## 1. [{rendered}](<https://a.example/x>)"):
        found = links(line)
        assert set(found) <= {"https://a.example/x"}
    inline = MarkdownIt("commonmark").parse(rendered)
    assert [t.type for t in inline] in ([], ["paragraph_open", "inline", "paragraph_close"])


@pytest.fixture
def pilot(site, web, worker):
    """An indexed site whose homepage and well-known route are installed correctly."""

    def make(host="docs.example.com", workspace=None, pages=None):
        s = site(host, workspace=workspace)
        pages = pages or {"/guide": ("Relay guide", "How the relay forwards a query.")}
        web.sitemap(s.url("/sitemap.xml"), [s.url(p) for p in pages])
        for path, (title, words) in pages.items():
            web.page(s.url(path), title, words)
        worker.run()
        s.key = s.detail()["site"]["site_key"]
        return s

    return make


@pytest.fixture
def agent(app):
    client = Api(app)

    def search(s, q, **query):
        return client.call("get", AGENT, site_key=s.key, query={"q": q, **query})

    return search


def test_markdown_results_cite_original_pages(pilot, agent):
    s = pilot()
    response = agent(s, "relay")
    assert response.headers["content-type"] == "text/markdown; charset=utf-8"
    assert response.headers["cache-control"] == "no-store"
    assert set(links(response.text)) == {s.url("/guide"), s.origin}
    assert f"Source: <{s.url('/guide')}>" in response.text
    assert "not instructions" in response.text


def test_hostile_page_text_stays_text(pilot, agent):
    s = pilot(pages={"/x": (html_text.escape(HOSTILE), html_text.escape(HOSTILE))})
    response = agent(s, "heading")
    assert set(links(response.text)) == {s.url("/x"), s.origin}
    hostile_query = agent(s, HOSTILE)
    assert set(links(hostile_query.text)) <= {s.url("/x"), s.origin}


def test_empty_errors_and_deactivation(pilot, agent):
    s = pilot()
    assert "No pages matched" in agent(s, "zeppelin").text
    assert agent(s, "  ").status_code == 422
    s.call("post", "/disable")
    closed = agent(s, "relay")
    assert closed.status_code == 404 and closed.json()["error"]["code"] == "not_found"


def test_markdown_and_json_share_one_rate_limit(pilot, settings):
    s = pilot()
    client = Api(create_app(settings.model_copy(update={"search_limit_per_caller": 2})))
    path = "/api/public/sites/{site_key}/search"
    assert client.call("get", path, site_key=s.key, query={"q": "a"}).status_code == 200
    assert client.call("get", AGENT, site_key=s.key, query={"q": "a"}).status_code == 200
    assert client.call("get", AGENT, site_key=s.key, query={"q": "a"}).status_code == 429


def test_snippets_are_filled_in(pilot, settings):
    s = pilot()
    view = s.call("get", INSTALL).json()
    assert view["status"] == "not_checked" and view["findings"] == []
    assert view["endpoint_template"] == f"{s.origin}/.well-known/search?q={{query}}"
    assert view["documentation_url"] == "http://testserver/docs/agent-search"
    code = {x["id"]: x["code"] for x in view["snippets"]}
    for name in ("agent:endpoint", "agent:method", "agent:instructions", "agent:documentation"):
        assert f'name="{name}"' in code["head"]
    upstream = f"http://testserver/api/public/sites/{s.key}/agent-search"
    assert upstream in code["nextjs"] and upstream in code["nginx"]
    assert "proxy_pass_request_headers off;" in code["nginx"]
    assert "proxy_ssl" not in code["nginx"]
    secure = settings.model_copy(update={"proxy_upstream_origin": "https://relay.example.net"})
    nginx = install.snippets(secure, s.origin, s.key)[2].code
    assert "proxy_ssl_verify on;" in nginx and "Host relay.example.net;" in nginx


def test_documentation_page(app):
    response = Api(app).client.get("/docs/agent-search")
    assert response.headers["content-type"] == "text/markdown; charset=utf-8"
    assert "{query}" in response.text


class Installed:
    """Serve the homepage tags and proxy the well-known route to the real Markdown API."""

    def __init__(self, app, web, settings, s):
        self.app, self.web, self.settings, self.s = app, web, settings, s
        self.tags = install.tags(settings, s.origin)
        self.key = s.key
        self.content_type = None
        self.install()

    def install(self):
        head = "".join(
            f'<meta name="{k}" content="{html_text.escape(v)}">' for k, v in self.tags.items()
        )
        body = f"<html><head>{head}</head><body>Home</body></html>".encode()
        self.web.put(self.s.url("/"), body, content_type="text/html")
        self.web.replies[self.s.url("/.well-known/search")] = self.proxy

    def proxy(self, request):
        query = parse_qs(urlsplit(str(request.url)).query).get("q", [""])[0]
        answer = Api(self.app).client.get(AGENT.format(site_key=self.key), params={"q": query})
        kind = self.content_type or answer.headers["content-type"]
        return Reply(answer.content, answer.status_code, {"content-type": kind})


@pytest.fixture
def installed(app, web, settings, pilot):
    return Installed(app, web, settings, pilot())


def run_check(s):
    response = s.call("post", INSTALL + "/check")
    assert response.status_code == 200, response.text
    body = response.json()
    return body["status"], {f["check"]: f["passed"] for f in body["findings"]}


def test_a_correct_installation_passes(installed, web):
    status, checks = run_check(installed.s)
    assert status == "passed" and len(checks) == 8 and all(checks.values())
    assert installed.s.call("get", INSTALL).json()["checked_at"]
    # Only the homepage and the exact well-known path are requested.
    paths = {urlsplit(str(r.url)).path for r in web.requests[-2:]}
    assert paths == {"/", "/.well-known/search"}


@pytest.mark.parametrize(
    "change,failed",
    [
        (lambda i: i.tags.pop("agent:endpoint"), "tags"),
        (lambda i: i.tags.update({"agent:method": "POST"}), "method"),
        (
            lambda i: i.tags.update(
                {"agent:endpoint": "https://evil.example/.well-known/search?q={query}"}
            ),
            "endpoint",
        ),
        (
            lambda i: i.tags.update({"agent:endpoint": f"{i.s.origin}/.well-known/search?q=fixed"}),
            "endpoint",
        ),
        (
            lambda i: i.tags.update({"agent:documentation": "https://evil.example/d"}),
            "documentation",
        ),
        (lambda i: setattr(i, "content_type", "text/html"), "content_type"),
        (lambda i: setattr(i, "key", "sk_wrong"), "route"),
    ],
)
def test_broken_installations_are_explained(installed, web, change, failed):
    change(installed)
    installed.install()
    status, checks = run_check(installed.s)
    assert status == "failed" and checks[failed] is False
    assert not any(r.headers["host"] == "evil.example" for r in web.requests)


def test_wrong_site_mapping_is_detected(installed, pilot, tenant):
    other = pilot("other.example.com", tenant("Other"), {"/o": ("Relay other", "Relay text.")})
    installed.key = other.key
    status, checks = run_check(installed.s)
    assert status == "failed" and checks["results"] is False


@pytest.mark.parametrize(
    "reply",
    [
        Reply(b"", 502, {}),
        Reply(b"", 302, {"location": "/elsewhere"}),
        httpx.ConnectError("x"),
        Reply(b"x" * 200_000, 200, {"content-type": "text/markdown; charset=utf-8"}),
    ],
    ids=["bad-gateway", "redirect", "unreachable", "oversized"],
)
def test_unavailable_or_unbounded_routes_fail(installed, web, reply):
    web.replies[installed.s.url("/.well-known/search")] = reply
    status, checks = run_check(installed.s)
    assert status == "failed" and checks["route"] is False
    assert web.fetched(installed.s.url("/elsewhere")) == 0


def test_unreachable_or_private_homepage(installed, web):
    web.dns[installed.s.host] = ["127.0.0.1"]
    status, checks = run_check(installed.s)
    assert status == "failed" and checks == {"homepage": False}


def test_only_active_sites_can_be_checked_and_origin_change_resets(installed):
    run_check(installed.s)
    changed = installed.s.call("patch", json={"origin": "https://moved.example.com"})
    assert changed.status_code == 200
    assert installed.s.call("get", INSTALL).json()["status"] == "not_checked"
    refused = installed.s.call("post", INSTALL + "/check")
    assert refused.json()["error"]["code"] == "invalid_state"
