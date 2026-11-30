"""Turn one HTML response into the text that may be indexed."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass

import trafilatura
from defusedxml.ElementTree import fromstring
from lxml import html as lxml_html

from app.crawl.policy import PolicyError, normalize_url

# Bump after changing extraction: the next sync then re-reads every page in full.
EXTRACTOR_VERSION = 1
MAX_TITLE = 300
MAX_HEADING = 300
MAX_PASSAGE = 1500
MAX_PASSAGES = 100
BOT_NAMES = ("robots", "sitemaprelaybot")
HTML_TYPES = ("text/html", "application/xhtml+xml")


@dataclass
class Passage:
    heading: str
    text: str


@dataclass
class Document:
    title: str
    headings: list[str]
    passages: list[Passage]
    snippet_limit: int | None  # None: no limit; 0: never show an excerpt

    def as_json(self) -> dict:
        return asdict(self)

    @property
    def content_hash(self) -> str:
        encoded = json.dumps(self.as_json(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(encoded.encode()).hexdigest()


class Excluded(Exception):
    """The page must not be in the index."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def robots_directives(values: list[str]) -> tuple[bool, int | None]:
    """Combine robots meta/header values into (noindex, snippet limit); strictest wins."""
    noindex = False
    limit: int | None = None
    for value in values:
        for token in value.lower().split(","):
            token = token.strip()
            if token in ("noindex", "none"):
                noindex = True
            elif token == "nosnippet":
                limit = 0
            elif token.startswith("max-snippet:"):
                try:
                    number = int(token.split(":", 1)[1].strip())
                except ValueError:
                    continue
                if number >= 0:
                    limit = number if limit is None else min(limit, number)
    return noindex, limit


def header_directives(headers) -> list[str]:
    values = []
    for value in headers.get_list("x-robots-tag"):
        # Optional "botname: directives" prefix; max-snippet: and unavailable_after: are not bots.
        match = re.match(r"\s*([a-z0-9_-]+)\s*:(.*)", value, re.I | re.S)
        if match and match[1].lower() not in (
            "max-snippet",
            "max-image-preview",
            "max-video-preview",
            "unavailable_after",
        ):
            if match[1].lower() not in BOT_NAMES:
                continue
            value = match[2]
        values.append(value)
    return values


def _decode(body: bytes, content_type: str) -> str:
    match = re.search(r"charset=[\"']?([\w.:-]+)", content_type, re.I) or re.search(
        r"<meta[^>]+charset=[\"']?([\w.:-]+)", body[:4096].decode("ascii", "replace"), re.I
    )
    try:
        return body.decode(match[1] if match else "utf-8", "replace")
    except LookupError:
        return body.decode("utf-8", "replace")


def _clean(text: str) -> str:
    return " ".join(text.replace("\x00", "").split())


def _split(text: str) -> list[str]:
    parts = []
    while len(text) > MAX_PASSAGE:
        window = text[:MAX_PASSAGE]
        sentence = max(window.rfind(mark) for mark in (". ", "! ", "? ", "。"))
        cut = sentence + 1 if sentence > MAX_PASSAGE // 2 else window.rfind(" ")
        if cut <= 0:
            cut = MAX_PASSAGE
        parts.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        parts.append(text)
    return parts


def _passages(xml: str) -> tuple[list[str], list[Passage]]:
    main = fromstring(xml.encode()).find("main")
    headings: list[str] = []
    passages: list[Passage] = []
    heading = ""
    buffer: list[str] = []

    def flush():
        for part in _split(_clean(" ".join(buffer))):
            passages.append(Passage(heading, part))
        buffer.clear()

    for block in main if main is not None else []:
        if block.tag == "head":
            flush()
            heading = _clean("".join(block.itertext()))[:MAX_HEADING]
            if heading:
                headings.append(heading)
        elif block.tag in ("list", "table"):
            buffer.append(" ".join(block.itertext()))
        else:
            buffer.append("".join(block.itertext()))
    flush()
    return headings[:MAX_PASSAGES], passages[:MAX_PASSAGES]


def extract(body: bytes, headers, url: str) -> tuple[Document, str | None]:
    """Return the document and the canonical URL the page declares, if any.

    The canonical is returned as declared (resolved against the page URL); the caller
    decides whether it is allowed.
    """
    content_type = headers.get("content-type", "")
    if content_type.split(";")[0].strip().lower() not in HTML_TYPES:
        raise Excluded("not_html")
    noindex, limit = robots_directives(header_directives(headers))
    if noindex:
        raise Excluded("noindex")
    text = _decode(body, content_type)
    try:
        tree = lxml_html.document_fromstring(
            text.encode("utf-8", "replace"), parser=lxml_html.HTMLParser(encoding="utf-8")
        )
    except (ValueError, lxml_html.etree.ParserError):
        raise Excluded("no_content") from None

    metas = [
        m.get("content", "")
        for m in tree.iter("meta")
        if (m.get("name") or "").strip().lower() in BOT_NAMES
    ]
    noindex, meta_limit = robots_directives(metas)
    if noindex:
        raise Excluded("noindex")
    limits = [x for x in (limit, meta_limit) if x is not None]

    declared = next(
        (
            link.get("href")
            for link in tree.iter("link")
            if "canonical" in (link.get("rel") or "").lower().split() and link.get("href")
        ),
        None,
    )
    if declared is None:
        match = re.search(r'<([^>]*)>\s*;[^,]*rel="?canonical"?', headers.get("link", ""), re.I)
        declared = match[1] if match else None
    canonical = None
    if declared:
        try:
            canonical = normalize_url(declared, base=url)
        except PolicyError:
            raise Excluded("canonical_out_of_scope") from None

    title = _clean(tree.findtext(".//title") or "")
    if not title:
        first = tree.find(".//h1")
        title = _clean(first.text_content()) if first is not None else ""

    # Text the owner withheld from snippets is not stored at all.
    for element in tree.xpath("//*[@data-nosnippet]"):
        if element.getparent() is not None:
            element.drop_tree()

    xml = trafilatura.extract(
        lxml_html.tostring(tree, encoding="unicode"),
        output_format="xml",
        include_comments=False,
        include_tables=True,
    )
    headings, passages = _passages(xml) if xml else ([], [])
    if not passages:
        raise Excluded("no_content")
    document = Document(
        title=(title or (headings[0] if headings else url))[:MAX_TITLE],
        headings=headings,
        passages=passages,
        snippet_limit=min(limits) if limits else None,
    )
    return document, canonical
