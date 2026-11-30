"""The single restricted fetch path for robots, sitemaps, pages and later diagnostics.

Every hop is checked: https only, a verified hostname, and only public addresses. The
connection is made to the address that was checked (the hostname still drives TLS and
the Host header), so a second DNS answer cannot redirect it. No cookies, credentials,
proxies or environment settings are used.
"""

import asyncio
import socket
import ssl
import zlib
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

import httpx

from app.crawl.policy import PolicyError, host_of, is_public_address, normalize_url

USER_AGENT = "SitemapRelayBot/0.1"
REDIRECTS = (301, 302, 303, 307, 308)

Resolver = Callable[[str], Awaitable[list[str]]]
TransportFactory = Callable[[], httpx.AsyncBaseTransport]


class FetchError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


@dataclass
class Response:
    status: int
    url: str
    headers: httpx.Headers
    body: bytes


async def system_resolver(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(info[4][0] for info in infos))


def default_transport() -> httpx.AsyncBaseTransport:
    # No keep-alive: a pooled connection to a shared address must not serve another host.
    return httpx.AsyncHTTPTransport(
        trust_env=False, limits=httpx.Limits(max_keepalive_connections=0)
    )


class Fetcher:
    def __init__(
        self,
        resolver: Resolver = system_resolver,
        transport: TransportFactory = default_transport,
        timeout: float = 20.0,
        max_redirects: int = 5,
    ):
        self.resolver = resolver
        self.transport = transport
        self.timeout = timeout
        self.max_redirects = max_redirects

    def fetch(
        self,
        url: str,
        allowed_hosts: Collection[str],
        max_bytes: int,
        headers: dict[str, str] | None = None,
    ) -> Response:
        return asyncio.run(self._fetch(url, allowed_hosts, max_bytes, headers or {}))

    async def _fetch(self, url, allowed_hosts, max_bytes, headers) -> Response:
        try:
            # One deadline covers name lookup, every redirect and the whole body.
            async with asyncio.timeout(self.timeout):
                for _ in range(self.max_redirects + 1):
                    url = self._check_url(url, allowed_hosts)
                    response = await self._hop(url, max_bytes, headers)
                    location = response.headers.get("location")
                    if response.status not in REDIRECTS or not location:
                        return response
                    try:
                        url = normalize_url(location, base=url)
                    except PolicyError as exc:
                        raise FetchError("out_of_scope", f"Redirect refused: {exc}.") from None
                raise FetchError("too_many_redirects", "The URL redirects too many times.")
        except (TimeoutError, httpx.TimeoutException):
            raise FetchError("timeout", "The server took too long to respond.") from None
        except (httpx.HTTPError, ssl.SSLError, OSError):
            raise FetchError("network_error", "The server could not be reached.") from None

    @staticmethod
    def _check_url(url: str, allowed_hosts: Collection[str]) -> str:
        try:
            url = normalize_url(url)
        except PolicyError as exc:
            raise FetchError("out_of_scope", f"URL refused: {exc}.") from None
        if host_of(url) not in allowed_hosts:
            raise FetchError("out_of_scope", "The hostname is not verified for this site.")
        return url

    async def _addresses(self, host: str) -> list[str]:
        try:
            addresses = await self.resolver(host)
        except OSError:
            addresses = []
        if not addresses:
            raise FetchError("dns_failed", "The hostname does not resolve.")
        # One private answer is enough to refuse: mixed answers are a rebinding tool.
        if not all(is_public_address(a) for a in addresses):
            raise FetchError("blocked_address", "The hostname resolves to a non-public address.")
        return addresses

    async def _hop(self, url: str, max_bytes: int, headers: dict[str, str]) -> Response:
        parts = urlsplit(url)
        addresses = await self._addresses(parts.hostname)
        # IPv4 first: container networks often have no IPv6 route.
        addresses.sort(key=lambda a: ":" in a)
        failure: Exception | None = None
        for address in addresses[:3]:
            netloc = f"[{address}]" if ":" in address else address
            request = httpx.Request(
                "GET",
                urlunsplit(("https", netloc, parts.path, parts.query, "")),
                headers={
                    **headers,
                    "Host": parts.hostname,
                    "User-Agent": USER_AGENT,
                    "Accept-Encoding": "gzip",
                },
                extensions={
                    "sni_hostname": parts.hostname,
                    "timeout": dict.fromkeys(("connect", "read", "write", "pool"), self.timeout),
                },
            )
            async with self.transport() as transport:
                try:
                    raw = await transport.handle_async_request(request)
                except httpx.ConnectError as exc:
                    failure = exc
                    continue
                try:
                    redirect = raw.status_code in REDIRECTS
                    body = b"" if redirect else await self._read(raw, max_bytes)
                finally:
                    await raw.aclose()
                return Response(raw.status_code, url, raw.headers, body)
        raise failure

    @staticmethod
    async def _read(response: httpx.Response, max_bytes: int) -> bytes:
        too_large = FetchError("too_large", "The response is larger than the limit.")
        encoding = response.headers.get("content-encoding", "identity").strip().lower()
        if encoding not in ("identity", "", "gzip", "x-gzip"):
            raise FetchError("bad_encoding", "The response uses an unsupported encoding.")
        inflate = zlib.decompressobj(16 + zlib.MAX_WBITS) if "gzip" in encoding else None
        body = bytearray()
        received = 0
        async for chunk in response.aiter_raw():
            received += len(chunk)
            if inflate:
                try:
                    chunk = inflate.decompress(chunk, max_bytes - len(body) + 1)
                except zlib.error:
                    raise FetchError("bad_encoding", "The compressed response is broken.") from None
            body.extend(chunk)
            if len(body) > max_bytes or received > max_bytes:
                raise too_large
        if inflate and received and not inflate.eof:
            raise FetchError("network_error", "The response ended early.")
        return bytes(body)
