"""Send a website's requests to a local copy of it, for pilot checks before going live.

Only name resolution and the socket are replaced. Scheme, hostname, address, redirect and
size rules apply exactly as for the real website.
"""

from urllib.parse import urlsplit

import httpx

from app.crawl.fetch import Fetcher

STAND_IN_ADDRESS = "93.184.216.34"


def local_fetcher(local_base: str, timeout: float) -> Fetcher:
    target = urlsplit(local_base)

    class ToLocal(httpx.AsyncHTTPTransport):
        async def handle_async_request(self, request):
            request.url = request.url.copy_with(
                scheme=target.scheme, host=target.hostname, port=target.port
            )
            return await super().handle_async_request(request)

    async def resolve(host: str) -> list[str]:
        return [STAND_IN_ADDRESS]

    return Fetcher(resolve, lambda: ToLocal(trust_env=False), timeout=timeout)
