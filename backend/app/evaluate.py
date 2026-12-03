"""Compare keyword and hybrid retrieval on a judged query set.

The set is JSON: {"queries": [{"q", "type", "split", "expected": [urls]}]}. type is
"exact", "natural" or "empty"; an empty query succeeds when nothing is returned, any other
when one of the expected pages is in the top five.
"""

import statistics
import time

from sqlalchemy.orm import Session

from app import search
from app.config import Settings
from app.embeddings import Embedder

TOP = 5
MODES = ("keyword", "hybrid")


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(fraction * (len(ordered) - 1)))]


def judge(query: dict, urls: list[str]) -> bool:
    if query["type"] == "empty":
        return not urls
    return bool(set(urls[:TOP]) & set(query["expected"]))


def evaluate(
    db: Session, settings: Settings, embedder: Embedder, site_key: str, queries: list[dict]
) -> dict:
    rows = []
    timings: dict[str, list[float]] = {mode: [] for mode in MODES}
    for query in queries:
        row = dict(query)
        for mode in MODES:
            site = search.active_site(db, site_key)
            started = time.perf_counter()
            semantic = search.QueryVector(None, "disabled")
            if mode == "hybrid":
                semantic = search.query_vector(db, settings, embedder, site.id, query["q"])
                if semantic.vector is None:
                    raise SystemExit(f"hybrid retrieval unavailable: {semantic.fallback}")
            response = search.search(db, settings, site_key, query["q"], TOP, semantic, count=False)
            timings[mode].append((time.perf_counter() - started) * 1000)
            urls = [r.url for r in response.results]
            row[mode] = {"ok": judge(query, urls), "urls": urls}
        rows.append(row)

    summary: dict = {}
    groups = sorted({(r.get("split", "all"), r["type"]) for r in rows})
    for split, kind in groups:
        chosen = [r for r in rows if r.get("split", "all") == split and r["type"] == kind]
        summary[f"{split}/{kind}"] = {
            "queries": len(chosen),
            **{mode: sum(r[mode]["ok"] for r in chosen) for mode in MODES},
        }
    latency = {
        mode: {
            "p50_ms": round(statistics.median(values), 1),
            "p95_ms": round(percentile(values, 0.95), 1),
        }
        for mode, values in timings.items()
    }
    return {
        "min_similarity": settings.semantic_min_similarity,
        "summary": summary,
        "latency": latency,
        "paraphrase_wins": [r["q"] for r in rows if r["hybrid"]["ok"] and not r["keyword"]["ok"]],
        "hybrid_regressions": [
            r["q"] for r in rows if r["keyword"]["ok"] and not r["hybrid"]["ok"]
        ],
        "queries": rows,
    }
