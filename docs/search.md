# Search

## Public API and page

| Address | What it is |
|---|---|
| `GET /api/public/sites/{siteKey}/search?q=…&limit=10` | JSON results, no sign-in |
| `/search/{siteKey}?q=…` | Hosted search page; the address can be shared |

- Only `active` sites answer. Unknown, unverified, disabled and deleted sites give the same 404.
- The query is 1 to 256 characters after trimming; `limit` is 1 to 20.
- One result per canonical page: title, URL, excerpt, last indexed time. Text is plain text.
  The excerpt is at most 300 characters, shorter under `max-snippet`, and `null` under `nosnippet`.
- `index_status` is `ready`, `indexing` (first sync pending) or `empty`.
- Errors: 404, 422, 429 (with `Retry-After`) and 503 when the database is unavailable.
- Limits per minute: 60 per caller address and 600 per site (`SEARCH_LIMIT_PER_CALLER`,
  `SEARCH_LIMIT_PER_SITE`).
- Queries are not logged or stored. Only daily counts per site, mode and fallback reason are kept.
- Responses are `no-store`. No cross-origin (CORS) headers are sent.

The Markdown variant for agents is described in [installation](installation.md).

## Retrieval

**Keyword.** PostgreSQL full-text search (English) over each page's title (weight A),
headings (B) and body (C), ranked with `ts_rank`; ties order by URL. All meaningful words
must appear somewhere in the page, so long questions often match nothing.

**Semantic.** The query is embedded by Ollama and compared by exact cosine similarity with
the passages of that site only. Passages below `SEMANTIC_MIN_SIMILARITY` (default 0.60) are
ignored, so unrelated queries can return nothing.

**Hybrid** merges both page rankings (50 candidates each) with reciprocal rank fusion (k = 60).

## Model

| Setting | Value |
|---|---|
| Model | `nomic-embed-text:v1.5` |
| Revision (manifest digest) | `0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f` |
| Dimension | 768 |
| Input | `search_document: <title>\n<heading>\n<text>`; queries use `search_query: ` |

```sh
make model     # once: downloads the model into the Ollama volume
make up
```

The server has no internet access; `make model` uses a separate one-off container. If the
installed digest differs from the configured revision, nothing is embedded and search uses
keywords. A new model needs `EMBEDDING_MODEL` and `EMBEDDING_REVISION` set in the app
configuration (and passed through `compose.yaml`); the embedder then re-embeds all passages.
A different dimension also needs a migration.

## Embedding worker

One `embedder` service. It takes queued passages in batches of 16, stores a vector only if
the passage still has the text that was embedded, and requeues missing or outdated vectors.
A passage the model rejects is set aside after 5 attempts. Search ignores any vector whose
text, model or revision no longer matches.

## When the model is unavailable

Search answers with keywords and records the reason (`unavailable`, `timeout`,
`model_missing`, `revision_mismatch`, `bad_response`, or `not_indexed` for a site with no
vectors yet). The query embedding has a 2 s deadline; after a failure the model is skipped
for 15 s. `HYBRID_ENABLED=false` turns semantic retrieval off. `/readyz` ignores Ollama.

## Evaluating

Query sets live in `eval/`. Against a running stack:

```sh
make evaluate SITE_KEY=sk_… QUERIES=eval/parthsoni.json
python3 scripts/latency.py http://localhost:8000 sk_… eval/parthsoni.json
```

A query succeeds if an expected page is in the top five, or, for `empty` queries, if nothing
is returned. Evaluation runs are included in the site's search counts.
