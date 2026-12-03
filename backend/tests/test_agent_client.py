"""The standalone test agent starts from a homepage address alone."""

import importlib.util
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "agent_client.py"
spec = importlib.util.spec_from_file_location("agent_client", SCRIPT)
agent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)

ORIGIN = "https://shop.example.com"
TAGS = {
    "agent:endpoint": ORIGIN + "/.well-known/search?q={query}",
    "agent:method": "GET",
}


@pytest.fixture
def server():
    routes: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status, kind, body = routes.get(self.path.split("?")[0], (404, "text/plain", ""))
            routes.setdefault("seen", []).append(self.path)
            self.send_response(status)
            self.send_header("content-type", kind)
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield routes, {ORIGIN: f"http://127.0.0.1:{httpd.server_port}"}
    httpd.shutdown()


def install(routes, tags=TAGS, answer=f"Source: <{ORIGIN}/page>\n", kind="text/markdown"):
    head = "".join(f'<meta name="{k}" content="{v}">' for k, v in tags.items())
    routes["/"] = (200, "text/html", f"<head>{head}</head>")
    routes["/.well-known/search"] = (200, kind, answer)
    routes["/page"] = (200, "text/html", "page")


def test_homepage_to_source(server):
    routes, mapping = server
    install(routes)
    result = agent.run(ORIGIN, "a & b?", f"{ORIGIN}/page", mapping)
    assert result["opened_source"] == f"{ORIGIN}/page" and len(result["requests"]) == 3
    assert "/.well-known/search?q=a%20%26%20b%3F" in routes["seen"]


@pytest.mark.parametrize(
    "setup",
    [
        {"tags": {}},
        {"tags": {**TAGS, "agent:method": "POST"}},
        {"tags": {**TAGS, "agent:endpoint": "https://evil.example/s?q={query}"}},
        {"kind": "text/html"},
        {"answer": "nothing"},
        {"answer": "Source: <https://evil.example/x>\n"},
        {"answer": f"Source: <{ORIGIN}/missing>\n"},
    ],
    ids=["no-tags", "method", "foreign-endpoint", "type", "empty", "foreign-source", "dead-link"],
)
def test_the_agent_refuses_broken_installations(server, setup):
    routes, mapping = server
    install(routes, **setup)
    with pytest.raises(agent.Failure):
        agent.run(ORIGIN, "q", None, mapping)


def test_unavailable_site():
    with pytest.raises(agent.Failure):
        agent.run(ORIGIN, "q", None, {ORIGIN: "http://127.0.0.1:1"})
