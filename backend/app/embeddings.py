"""The private Ollama server: one pinned model, verified by its digest."""

import threading
import time

import httpx

from app.config import Settings
from app.models import EMBEDDING_DIMENSION

# nomic-embed-text expects the task to be named in the input.
QUERY_PREFIX = "search_query: "
DOCUMENT_PREFIX = "search_document: "
REVISION_TTL_SECONDS = 60


class ModelError(Exception):
    """reason: unavailable, timeout, model_missing, revision_mismatch or bad_response."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason} {detail}".strip())
        self.reason = reason


class Embedder:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        self.client = httpx.Client(
            base_url=settings.ollama_url, transport=transport, trust_env=False
        )
        self._verified_until = 0.0
        self._broken_until = 0.0
        self._broken_reason = "unavailable"
        self._lock = threading.Lock()

    def _request(self, method: str, path: str, timeout: float, **kwargs) -> dict:
        try:
            response = self.client.request(method, path, timeout=timeout, **kwargs)
        except httpx.TimeoutException:
            raise ModelError("timeout") from None
        except httpx.HTTPError:
            raise ModelError("unavailable") from None
        if response.status_code == 404:
            raise ModelError("model_missing")
        if response.status_code != 200:
            raise ModelError("bad_response", f"HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError:
            raise ModelError("bad_response") from None

    def installed_revision(self, timeout: float) -> str:
        wanted = self.settings.embedding_model
        for model in self._request("GET", "/api/tags", timeout).get("models", []):
            if model.get("name") == wanted:
                return model.get("digest", "")
        raise ModelError("model_missing")

    def verify(self, timeout: float) -> None:
        if time.monotonic() < self._verified_until:
            return
        found = self.installed_revision(timeout)
        if found != self.settings.embedding_revision:
            raise ModelError("revision_mismatch", found)
        self._verified_until = time.monotonic() + REVISION_TTL_SECONDS

    def embed(self, texts: list[str], timeout: float) -> list[list[float]]:
        self.verify(timeout)
        body = {
            "model": self.settings.embedding_model,
            "input": texts,
            "truncate": True,
            "keep_alive": -1,  # stay loaded so queries do not pay for a cold start
        }
        vectors = self._request("POST", "/api/embed", timeout, json=body).get("embeddings")
        if (
            not isinstance(vectors, list)
            or len(vectors) != len(texts)
            or any(len(v) != EMBEDDING_DIMENSION for v in vectors)
        ):
            raise ModelError("bad_response", "unexpected vector shape")
        return vectors

    def embed_query(self, query: str) -> list[float]:
        """Fail fast: after a failure, searches skip the model for a short while."""
        with self._lock:
            if time.monotonic() < self._broken_until:
                raise ModelError(self._broken_reason)
        try:
            return self.embed(
                [QUERY_PREFIX + query], self.settings.query_embedding_timeout_seconds
            )[0]
        except ModelError as exc:
            with self._lock:
                self._broken_until = time.monotonic() + self.settings.model_retry_seconds
                self._broken_reason = exc.reason
                self._verified_until = 0.0
            raise
