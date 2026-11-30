"""Which origins, URLs and network addresses the crawler may touch."""

import ipaddress
import re
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

import idna

MAX_URL_LENGTH = 2000
_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
_PRIVATE_SUFFIXES = ("localhost", "local", "localdomain", "internal", "home.arpa", "onion")
_BLOCKED_V6 = tuple(
    ipaddress.ip_network(n)
    for n in ("::/96", "64:ff9b::/96", "64:ff9b:1::/48", "2001::/32", "2002::/16", "fec0::/10")
)


class PolicyError(ValueError):
    pass


def normalize_host(host: str) -> str:
    """Return the ASCII form of a public DNS hostname, or raise."""
    host = host.strip().rstrip(".")
    try:
        ascii_host = idna.encode(host, uts46=True).decode().lower()
    except (idna.IDNAError, UnicodeError):
        raise PolicyError("not a valid hostname") from None
    labels = ascii_host.split(".")
    if len(ascii_host) > 253 or len(labels) < 2 or not all(_LABEL.match(x) for x in labels):
        raise PolicyError("not a public hostname")
    # A numeric last label means an IP address in one of its many spellings.
    if labels[-1].isdigit() or re.fullmatch(r"0x[0-9a-f]*", labels[-1]):
        raise PolicyError("IP addresses are not allowed")
    if any(ascii_host == s or ascii_host.endswith("." + s) for s in _PRIVATE_SUFFIXES):
        raise PolicyError("private hostnames are not allowed")
    return ascii_host


def normalize_url(url: str, base: str | None = None) -> str:
    """Canonical form of an https URL on the default port, without fragment or credentials."""
    url = url.strip()
    if any(ord(c) < 32 or c == "\\" for c in url):
        raise PolicyError("URL has forbidden characters")
    try:
        parts = urlsplit(urljoin(base, url) if base else url)
        port = parts.port
    except ValueError:
        raise PolicyError("URL is malformed") from None
    if parts.scheme.lower() != "https":
        raise PolicyError("only https URLs are allowed")
    if parts.username is not None or parts.password is not None:
        raise PolicyError("URLs with credentials are not allowed")
    if port not in (None, 443):
        raise PolicyError("only port 443 is allowed")
    host = normalize_host(parts.hostname or "")
    # urljoin resolves dot segments, including for absolute URLs.
    path = (
        urlsplit(urljoin(f"https://{host}/", "." + (parts.path or "/"))).path
        if ("/." in parts.path)
        else (parts.path or "/")
    )
    path = quote(path, safe="/%:@!$&'()*+,;=-._~")
    query = quote(parts.query, safe="/%:@!$&'()*+,;=-._~?")
    result = urlunsplit(("https", host, path, query, ""))
    if len(result) > MAX_URL_LENGTH:
        raise PolicyError("URL is too long")
    return result


def host_of(url: str) -> str:
    return urlsplit(url).hostname or ""


def parse_origin(value: str) -> tuple[str, str]:
    """Accept `example.com` or `https://example.com/`; return (origin, host)."""
    value = value.strip()
    if "://" not in value:
        value = "https://" + value
    url = normalize_url(value)
    parts = urlsplit(url)
    if parts.path != "/" or parts.query or "#" in value:
        raise PolicyError("enter the site origin only, without a path")
    return f"https://{parts.hostname}", parts.hostname


def is_public_address(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    if address.version == 6:
        if address.ipv4_mapped:
            address = address.ipv4_mapped
        elif address.scope_id or any(address in network for network in _BLOCKED_V6):
            return False
    return address.is_global and not address.is_multicast and not address.is_reserved
