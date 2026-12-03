#!/usr/bin/env python3
"""A compatible agent: given only a homepage, find its search, ask, and open a source.

    python3 scripts/agent_client.py https://example.com "what do you offer?" \
        [--expect URL] [--map https://example.com=http://localhost:8088] [--trace out.json]

--map sends requests for an origin to a local copy (pilot proof before going live).
Standard library only. Website text is printed, never interpreted.
"""

import argparse
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

AGENT = "SitemapRelayTestAgent/1.0"
MAX_BYTES = 2 * 1024 * 1024


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        name = (data.get("name") or "").lower()
        if tag == "meta" and name.startswith("agent:"):
            self.values.setdefault(name, data.get("content") or "")


class Failure(Exception):
    pass


def origin_of(url):
    parts = urllib.parse.urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def get(url, mapping, trace):
    target = url
    for public, local in mapping.items():
        if origin_of(url) == public:
            target = local + url[len(public):]
    request = urllib.request.Request(target, headers={"User-Agent": AGENT})
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=20) as response:
            status, headers, body = response.status, response.headers, response.read(MAX_BYTES)
    except urllib.error.HTTPError as error:
        status, headers, body = error.code, error.headers, error.read(MAX_BYTES)
    except (urllib.error.URLError, TimeoutError) as error:
        raise Failure(f"{url} is unreachable: {error}") from None
    kind = headers.get("content-type", "")
    trace.append({"request": url, "served_by": target, "status": status, "content_type": kind})
    return status, kind, body.decode("utf-8", "replace")


def run(homepage, query, expect, mapping):
    trace = []
    origin = origin_of(homepage)
    status, _, page = get(origin + "/", mapping, trace)
    if status != 200:
        raise Failure(f"homepage answered {status}")
    parser = Tags()
    parser.feed(page)
    tags = parser.values
    template = tags.get("agent:endpoint", "")
    if not template:
        raise Failure("the homepage advertises no agent:endpoint")
    if tags.get("agent:method", "").upper() != "GET":
        raise Failure("agent:method is not GET")
    if "{query}" not in template:
        raise Failure("agent:endpoint has no {query} placeholder")
    endpoint = urllib.parse.urljoin(origin + "/", template)
    if origin_of(endpoint) != origin:
        raise Failure("agent:endpoint is on another origin")
    url = endpoint.replace("{query}", urllib.parse.quote(query, safe=""))
    status, kind, answer = get(url, mapping, trace)
    if status != 200:
        raise Failure(f"search answered {status}")
    if not kind.lower().startswith("text/markdown"):
        raise Failure(f"search answered {kind!r}, not Markdown")
    sources = re.findall(r"^Source: <([^<>\s]+)>$", answer, re.M)
    if not sources:
        raise Failure("search returned no sources")
    if any(origin_of(source) != origin for source in sources):
        raise Failure("a source is on another website")
    if expect and expect not in sources:
        raise Failure(f"expected source is not among the results: {sources}")
    chosen = expect or sources[0]
    status, _, _ = get(chosen, mapping, trace)
    if status != 200:
        raise Failure(f"source link answered {status}")
    return {"homepage": homepage, "query": query, "tags": tags, "sources": sources,
            "opened_source": chosen, "requests": trace, "answer": answer}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("homepage")
    parser.add_argument("query")
    parser.add_argument("--expect", help="source URL that must appear in the results")
    parser.add_argument("--map", action="append", default=[], metavar="ORIGIN=LOCAL")
    parser.add_argument("--trace", help="write the full trace as JSON")
    args = parser.parse_args(argv)
    mapping = dict(item.split("=", 1) for item in args.map)
    try:
        result = run(args.homepage, args.query, args.expect, mapping)
    except Failure as failure:
        print(f"FAIL: {failure}", file=sys.stderr)
        return 1
    if args.trace:
        with open(args.trace, "w") as handle:
            json.dump(result, handle, indent=2)
    for step in result["requests"]:
        local = "" if step["served_by"] == step["request"] else " [local copy]"
        print(f"GET {step['request']} -> {step['status']}{local}")
    print(f"PASS: {len(result['sources'])} sources; opened {result['opened_source']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
