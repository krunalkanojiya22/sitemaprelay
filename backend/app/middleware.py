import logging
import time

from starlette.datastructures import Headers, MutableHeaders

from app.errors import error_response
from app.metrics import RequestStats

log = logging.getLogger("sitemaprelay.request")

MAX_BODY_BYTES = 64 * 1024
CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)


class HttpGuard:
    """Body size limit, origin check, security headers, and a log without query strings."""

    def __init__(self, app, allowed_origins: set[str], stats: RequestStats | None = None):
        self.app = app
        self.allowed_origins = allowed_origins
        self.stats = stats

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        started = time.perf_counter()
        path = scope["path"]
        status = 500

        async def send_wrapper(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Content-Security-Policy"] = CSP
                if path.startswith("/api/") or path in ("/healthz", "/readyz"):
                    headers["Cache-Control"] = "no-store"
            await send(message)

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > MAX_BODY_BYTES:
                response = error_response(413, "payload_too_large", "The request is too large.")
                return await response(scope, receive, send_wrapper)
            if not message.get("more_body", False):
                break

        unsafe = scope["method"] not in ("GET", "HEAD", "OPTIONS")
        if unsafe and path.startswith("/api/"):
            origin = Headers(scope=scope).get("origin")
            if origin not in self.allowed_origins:
                response = error_response(
                    403, "origin_not_allowed", "This request came from an untrusted origin."
                )
                return await response(scope, receive, send_wrapper)

        replayed = False

        async def replay():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        try:
            await self.app(scope, replay, send_wrapper)
        finally:
            seconds = time.perf_counter() - started
            # Route template, never the raw path: paths can carry site keys and tokens.
            route = getattr(scope.get("route"), "path", None) or "unmatched"
            log.info("%s %s %s %.1fms", scope["method"], route, status, seconds * 1000)
            if self.stats is not None:
                self.stats.record(route, scope["method"], status, seconds)
