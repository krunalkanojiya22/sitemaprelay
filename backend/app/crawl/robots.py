from protego import Protego

from app.crawl.fetch import USER_AGENT, Fetcher, FetchError

MAX_ROBOTS_BYTES = 512 * 1024
AGENT = USER_AGENT.split("/")[0]


class Robots:
    """Rules of one host. `available` is False when they could not be determined."""

    def __init__(self, rules: Protego | None, available: bool = True):
        self.rules = rules
        self.available = available

    def allows(self, url: str) -> bool:
        if not self.available:
            return False
        return self.rules is None or self.rules.can_fetch(url, AGENT)

    @property
    def sitemaps(self) -> list[str]:
        return list(self.rules.sitemaps) if self.rules else []

    @property
    def crawl_delay(self) -> float:
        delay = self.rules.crawl_delay(AGENT) if self.rules else None
        return float(delay or 0)


def load_robots(fetcher: Fetcher, host: str, allowed_hosts) -> Robots:
    try:
        response = fetcher.fetch(f"https://{host}/robots.txt", allowed_hosts, MAX_ROBOTS_BYTES)
    except FetchError:
        return Robots(None, available=False)
    if response.status == 200:
        return Robots(Protego.parse(response.body.decode("utf-8", "replace")))
    # RFC 9309: a missing file allows everything; server errors allow nothing.
    if 400 <= response.status < 500 and response.status != 429:
        return Robots(None)
    return Robots(None, available=False)
