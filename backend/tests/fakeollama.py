"""An Ollama stand-in: texts about the same concept get nearby vectors."""

import json
import re

import httpx

from app.models import EMBEDDING_DIMENSION

REVISION = "rev-1"
CONCEPTS = [
    {"car", "automobile", "vehicle", "motoring"},
    {"bread", "baking", "loaf", "sourdough"},
    {"harbour", "port", "ships", "dock"},
]


def vector_for(text: str) -> list[float]:
    words = set(re.findall(r"[a-z]+", text.split(": ", 1)[-1].lower()))
    vector = [0.0] * EMBEDDING_DIMENSION
    for index, concept in enumerate(CONCEPTS):
        if words & concept:
            vector[index] = 1.0
    if not any(vector):
        vector[-1] = 1.0 if "searchable" in words else 0.0
        vector[-2] = 0.0 if vector[-1] else 1.0
    return vector


class FakeOllama:
    def __init__(self):
        self.failure: Exception | None = None
        self.revision = REVISION
        self.installed = True
        self.inputs: list[str] = []
        self.on_embed = None
        self.reject: str | None = None

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.failure:
            raise self.failure
        if request.url.path == "/api/tags":
            models = [{"name": "nomic-embed-text:v1.5", "digest": self.revision}]
            return httpx.Response(200, json={"models": models if self.installed else []})
        texts = json.loads(request.content)["input"]
        if self.reject and any(self.reject in t for t in texts):
            return httpx.Response(400, json={"error": "bad input"})
        self.inputs += texts
        if self.on_embed:
            self.on_embed()
        return httpx.Response(200, json={"embeddings": [vector_for(t) for t in texts]})

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)
