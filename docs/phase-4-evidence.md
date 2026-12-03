# Phase 4 evidence: installation and agent discovery

Date: 2026-12-03. Everything here was run locally. No DNS record, no live site and no production service was changed.

## What was built

- `GET /api/public/sites/{site_key}/agent-search`: Markdown results (default 5), with every title and excerpt escaped and marked as quoted content.
- Discovery tags (`agent:endpoint`, `agent:method`, `agent:instructions`, `agent:documentation`) and copy-ready snippets for the head, a Next.js route and an nginx rule.
- Installation check (`POST .../installation/check`, `check-installation` CLI, dashboard panel). It reads the homepage tags, then only `<origin>/.well-known/search`, with no redirects, a 128 KB cap, and results that must be pages of that site.
- Agent documentation at `/docs/agent-search`.
- A standalone test agent: `scripts/agent_client.py`. It starts from a homepage, finds the search from the tags, searches and opens a source.

## Pilot setup

| | Portfolio (throwaway copy) | parthsoni.in stand-in |
|---|---|---|
| Source | copy of `krunalkanojiya`, original untouched; `.env*` and `.git` left out | one public GET of the homepage, tags added |
| Proxy | nginx rule (the portfolio is `output: 'export'`, so a Next.js route cannot run) | same nginx rule |
| Index | 96 pages, all passages embedded | 13 pages, all embedded |
| Verification | marked verified in a separate local test database | same |

Both sites' tags name the real origin; the agent's `--map ORIGIN=LOCAL` sends those requests to the local copy.

## Results

**Installation checks.** Both pilot copies pass. Four broken installs are each reported with a specific finding: missing tags, wrong site key, wrong content type, dead upstream. The outputs are in `docs/pilot/negative-cases.txt`.

**Proxy behaviour.** A hung upstream returns 502 (Next.js route) or 504 (nginx). Disabling a site makes the proxy return 404. The Next.js snippet was also tested on a sample app.

**Test agent from the homepage** (traces in `docs/pilot/traces/`). Four runs, all PASS:

| Site | Query | Opened source |
|---|---|---|
| portfolio | `HNSW algorithm` | `/blog/hnsw-algorithm-explained` |
| portfolio | `how do I split documents into pieces before retrieval` | `/blog/how-to-choose-chunk-size-for-rag` |
| parthsoni | `CSS grid` | `/blog/css-grid-mental-model/` |
| parthsoni | `how do I make my website load quicker` | `/blog/wordpress-without-the-bloat/` |

Only one exact and one natural-language query ran per site, so this shows the discovery path works, not search quality.

**Search quality**, full judged sets (`docs/pilot/eval-*.txt`, similarity threshold 0.60):

| Set | Queries with an expected page | Keyword only | Hybrid | Empty-answer queries returning results |
|---|---|---|---|---|
| portfolio (39) | 29 | 19 | 29 | 1 of 10 (`how to train a puppy`) |
| parthsoni (28) | 18 | 8 | 18 | 0 of 10 |

Hybrid latency: portfolio p50 61.5 ms / p95 108.7 ms; parthsoni p50 47.9 ms / p95 65.9 ms (keyword p50 under 4 ms).

**Test suite.** `make test`: 379 backend tests, ruff clean; frontend types, lint, typecheck, 12 tests and build pass.

## Limits of this evidence

- The judged answers were written by us, not reviewed by the site owners, and the 0.60 threshold was picked using all queries. Hybrid scored 100% on both the tune and test splits, but the split is not independent.
- The one false positive on the portfolio shows the threshold does not remove every off-topic result.
- Four agent runs show discovery works; they are not a measure of how often an agent succeeds.
- The installation check runs in the web service, not behind the worker firewall.
- The caller rate limit is shared by every visitor behind a customer's proxy, because the proxy hides the caller.
- Live DNS verification, production HTTPS, and recovery from a killed worker container were not tried.
- The real parthsoni.in has no tags or route; the dashboard check against it correctly reported "not installed". Installing on the live portfolio or parthsoni.in needs the owner's separate go-ahead.
