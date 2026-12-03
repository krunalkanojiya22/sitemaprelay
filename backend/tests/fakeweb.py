"""A website served from memory behind the real fetch policy.

Only name resolution and the socket are replaced; scheme, hostname, address, redirect
and size checks run exactly as in production.
"""

import gzip
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from app import syncs
from app.crawl.fetch import Fetcher
from app.ingest import SyncJob

PUBLIC_IP = "93.184.216.34"
SITES = "/api/workspaces/{workspace_id}/sites"
SITE = SITES + "/{site_id}"


class Chunks(httpx.AsyncByteStream):
    def __init__(self, body: bytes):
        self.body = body

    async def __aiter__(self):
        for start in range(0, len(self.body), 4096):
            yield self.body[start : start + 4096]


@dataclass
class Reply:
    body: bytes
    status: int
    headers: dict


def html(title: str, text: str, head: str = "", body: str = "") -> bytes:
    paragraph = f"{text} " * 8
    return (
        f"<html><head><title>{title}</title>{head}</head><body><article>"
        f"<h1>{title}</h1><p>{paragraph}</p><h2>Details</h2>"
        f"<p>More about {title}. {paragraph}</p>{body}</article></body></html>"
    ).encode()


class FakeWeb:
    def __init__(self):
        self.replies: dict[str, Reply | BaseException | Callable] = {}
        self.dns: dict[str, list[str]] = {}
        self.txt: dict[str, list[str]] = {}
        self.requests: list[httpx.Request] = []

    # --- content ------------------------------------------------------------
    def put(self, url: str, body: bytes = b"", status: int = 200, **headers) -> None:
        named = {k.replace("_", "-"): v for k, v in headers.items()}
        self.replies[url] = Reply(body, status, named)

    def page(
        self,
        url: str,
        title: str,
        text: str = "Searchable words here.",
        head: str = "",
        body: str = "",
        **headers,
    ) -> None:
        headers.setdefault("content_type", "text/html; charset=utf-8")
        self.put(url, html(title, text, head, body), **headers)

    def sitemap(self, url: str, locations: list[str], index: bool = False, zipped=False):
        root, item = ("sitemapindex", "sitemap") if index else ("urlset", "url")
        entries = "".join(f"<{item}><loc>{u}</loc></{item}>" for u in locations)
        body = (
            f'<?xml version="1.0" encoding="UTF-8"?><{root} '
            f'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{entries}</{root}>'
        ).encode()
        self.put(url, gzip.compress(body) if zipped else body)

    # --- network ------------------------------------------------------------
    async def resolve(self, host: str) -> list[str]:
        return self.dns.get(host, [PUBLIC_IP])

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = f"https://{request.headers['host']}{request.url.raw_path.decode()}"
        # A reply registered without a query string answers any query.
        reply = self.replies.get(url) or self.replies.get(url.split("?")[0], Reply(b"", 404, {}))
        if callable(reply):
            reply = reply(request)
        if isinstance(reply, BaseException):
            raise reply
        etag = reply.headers.get("etag")
        if etag and request.headers.get("if-none-match") == etag:
            return httpx.Response(304, headers=reply.headers, stream=Chunks(b""))
        return httpx.Response(reply.status, headers=reply.headers, stream=Chunks(reply.body))

    def fetcher(self, **kwargs) -> Fetcher:
        return Fetcher(self.resolve, lambda: httpx.MockTransport(self.handle), **kwargs)

    def txt_lookup(self, name: str) -> list[str]:
        return self.txt.get(name, [])

    def fetched(self, url: str) -> int:
        return sum(
            f"https://{r.headers['host']}{r.url.raw_path.decode()}" == url for r in self.requests
        )


@dataclass
class SiteHandle:
    workspace: object
    web: FakeWeb
    id: str
    host: str

    @classmethod
    def register(cls, workspace, web, host):
        response = workspace.owner.call(
            "post", SITES, workspace_id=workspace.id, json={"origin": f"https://{host}"}
        )
        assert response.status_code == 201, response.text
        return cls(workspace, web, response.json()["site"]["id"], host)

    @property
    def origin(self) -> str:
        return f"https://{self.host}"

    def url(self, path: str) -> str:
        return self.origin + path

    def call(self, method: str, suffix: str = "", client=None, **kwargs):
        return (client or self.workspace.owner).call(
            method, SITE + suffix, workspace_id=self.workspace.id, site_id=self.id, **kwargs
        )

    def detail(self) -> dict:
        return self.call("get").json()

    def publish_challenge(self, host_id: str | None = None) -> str:
        hosts = self.detail()["hosts"]
        row = next(h for h in hosts if h["id"] == host_id) if host_id else hosts[0]
        challenge = row["challenge"]
        self.web.txt[challenge["record_name"]] = [challenge["record_value"]]
        return row["id"]

    def verify(self, host_id: str | None = None):
        host_id = self.publish_challenge(host_id)
        response = self.call("post", "/hosts/{host_id}/verify", host_id=host_id)
        assert response.status_code == 200, response.text
        return response


class Worker:
    def __init__(self, engine, settings, web: FakeWeb):
        self.engine = engine
        self.settings = settings
        self.web = web

    def job(self, claimed, **kwargs) -> SyncJob:
        kwargs.setdefault("sleep", lambda seconds: None)
        return SyncJob(self.engine, self.settings, self.web.fetcher(), *claimed, **kwargs)

    def claim(self):
        return syncs.claim(self.engine, self.settings)

    def run(self, **kwargs) -> int:
        count = 0
        while claimed := self.claim():
            self.job(claimed, **kwargs).execute()
            count += 1
        return count
