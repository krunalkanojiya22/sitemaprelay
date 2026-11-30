"""Find the page URLs of a site from its sitemaps."""

import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit
from xml.etree.ElementTree import ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from app.crawl.fetch import Fetcher, FetchError
from app.crawl.policy import MAX_URL_LENGTH, PolicyError, host_of, normalize_url
from app.crawl.robots import Robots


@dataclass(frozen=True)
class Limits:
    max_urls: int = 5000
    max_sitemaps: int = 200
    max_depth: int = 3
    max_bytes: int = 10 * 1024 * 1024  # per sitemap, after decompression


@dataclass
class Discovery:
    urls: list[str] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)  # listed URLs outside the verified hosts
    read: int = 0  # sitemaps parsed successfully
    code: str | None = None  # first problem; None means discovery is complete
    message: str | None = None

    @property
    def complete(self) -> bool:
        return self.code is None

    def problem(self, code: str, message: str) -> None:
        if self.code is None:
            self.code, self.message = code, message


class SitemapError(Exception):
    pass


def parse_sitemap(body: bytes, max_bytes: int) -> tuple[str, list[str]]:
    """Return ("index" | "urlset", locations)."""
    if body[:2] == b"\x1f\x8b":
        inflate = zlib.decompressobj(16 + zlib.MAX_WBITS)
        try:
            body = inflate.decompress(body, max_bytes + 1)
        except zlib.error:
            raise SitemapError("broken gzip data") from None
        if len(body) <= max_bytes and not inflate.eof:
            raise SitemapError("truncated gzip data")
    if len(body) > max_bytes:
        raise SitemapError("larger than the limit after decompression")
    try:
        root = fromstring(body, forbid_dtd=True)
    except (ParseError, DefusedXmlException, ValueError, LookupError):
        raise SitemapError("not valid sitemap XML") from None

    def name(element) -> str:
        return element.tag.rsplit("}", 1)[-1]

    kinds = {"urlset": "url", "sitemapindex": "sitemap"}
    if name(root) not in kinds:
        raise SitemapError("not a sitemap")
    wanted = kinds[name(root)]
    locations = [
        loc.text.strip()
        for entry in root
        if name(entry) == wanted
        for loc in entry
        if name(loc) == "loc" and loc.text and loc.text.strip()
    ]
    return ("index" if wanted == "sitemap" else "urlset"), locations


def discover(
    fetcher: Fetcher,
    origin: str,
    configured: str | None,
    hosts: set[str],
    robots: Robots,
    limits: Limits,
    pause: Callable[[str], None],
) -> Discovery:
    """Prefer the configured sitemap, then robots.txt declarations, then /sitemap.xml."""
    found = Discovery()
    if not robots.available:
        found.problem("robots_unavailable", "robots.txt could not be read, so nothing is crawled.")
        return found
    roots = [configured] if configured else robots.sitemaps or [f"{origin}/sitemap.xml"]
    queue = [(url, 0) for url in roots]
    visited: set[str] = set()
    seen: set[str] = set()

    while queue:
        raw, depth = queue.pop(0)
        try:
            url = normalize_url(raw)
        except PolicyError:
            found.problem("sitemap_out_of_scope", "A sitemap URL is not an allowed https URL.")
            continue
        if url in visited:
            continue
        if host_of(url) not in hosts:
            found.problem(
                "sitemap_out_of_scope", "A sitemap is on a hostname that is not verified."
            )
            continue
        if len(visited) >= limits.max_sitemaps:
            found.problem("sitemap_limit", "There are more sitemaps than the limit.")
            break
        visited.add(url)
        pause(host_of(url))
        try:
            response = fetcher.fetch(url, hosts, limits.max_bytes)
        except FetchError as exc:
            found.problem(
                "sitemap_unreachable",
                f"Could not fetch {urlsplit(url).path[:200]}: {exc.message}",
            )
            continue
        if response.status != 200:
            found.problem(
                "sitemap_unreachable",
                f"{urlsplit(url).path[:200]} answered HTTP {response.status}.",
            )
            continue
        try:
            kind, locations = parse_sitemap(response.body, limits.max_bytes)
        except SitemapError as exc:
            found.problem("sitemap_invalid", f"{urlsplit(url).path[:200]} is {exc}.")
            continue
        found.read += 1
        if kind == "index":
            if depth >= limits.max_depth:
                found.problem("sitemap_depth", "Sitemap indexes are nested too deeply.")
                continue
            queue.extend((child, depth + 1) for child in locations)
            continue
        for location in locations:
            try:
                page = normalize_url(location)
                in_scope = host_of(page) in hosts
            except PolicyError:
                parts = location.split(":", 1)[0].lower()
                too_long = len(location.encode()) > MAX_URL_LENGTH
                if parts not in ("http", "https") or too_long or " " in location:
                    continue  # not a web URL at all
                page, in_scope = location, False
            if page in seen:
                continue
            if len(seen) >= limits.max_urls:
                found.problem("url_limit", f"The sitemap lists more than {limits.max_urls} URLs.")
                return found
            seen.add(page)
            (found.urls if in_scope else found.rejected).append(page)
    return found
