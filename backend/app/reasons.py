"""Safe, actionable text for why a sitemap URL is not indexed."""

REASONS = {
    "out_of_scope": "Not an https URL on a verified hostname.",
    "robots_disallowed": "robots.txt disallows this URL.",
    "robots_unavailable": "robots.txt could not be read. It will be tried again.",
    "noindex": "The page asks not to be indexed.",
    "canonical_out_of_scope": "The page names a canonical URL that is not on a verified hostname.",
    "redirect_out_of_scope": "The URL redirects outside the verified hostnames.",
    "not_html": "Not an HTML page.",
    "extraction_error": "The page could not be read. Its earlier copy was kept.",
    "no_content": "No readable text was found.",
    "too_large": "The page is larger than the limit.",
    "not_found": "The page answered 404 Not Found.",
    "gone": "The page answered 410 Gone.",
    "unauthorized": "The page requires sign-in.",
    "rate_limited": "The server asked us to slow down. It will be tried again.",
    "server_error": "The server answered with an error. It will be tried again.",
    "unexpected_status": "The server answered with an unexpected status.",
    "timeout": "The server took too long to respond.",
    "network_error": "The server could not be reached.",
    "dns_failed": "The hostname did not resolve.",
    "blocked_address": "The hostname resolves to a non-public address.",
    "too_many_redirects": "The URL redirects too many times.",
    "bad_encoding": "The response used an unsupported or broken encoding.",
}


def describe(code: str | None) -> str | None:
    if code is None:
        return None
    return REASONS.get(code, "The URL could not be processed.")
