# Local release candidate checklist (Phase 5A)

Status: **local release run done, 13 of 13 gates pass** (2026-12-03). The gates below were written
before the release run. Measured values go in the "Results" section at the end; a gate is never
changed after seeing a result without a dated note saying why.

## Environment

| Item | Value |
|---|---|
| Machine | Apple M2, 8 GB RAM, macOS (Darwin 27.2) |
| Docker Desktop | 2 CPUs, about 3.8 GB memory for all containers |
| Model | `nomic-embed-text:v1.5`, pinned digest `0a109f42…e45e59f` (see `docs/search.md`) |
| Stack | `compose.yaml` as committed, fresh volumes (database and model), project `sitemaprelay-rc` |
| Dataset | `https://parthsoni.in` (13 pages) and `https://krunalkanojiya.com` (96 pages), each in its own workspace |
| Judged queries | `eval/parthsoni.json` (28, 18 with an expected page), `eval/portfolio.json` (39, 29 with an expected page) |

Both sites are real public sites the owner authorised us to crawl. Ownership proof uses a
controlled DNS stand-in (`scripts/stub_dns.py`) that serves the challenge TXT record to the
stack, so the real verification code runs without touching real DNS.

## Gates (pass/fail, set before the run)

| # | Gate | Pass when |
|---|---|---|
| G1 | Critical workflows | Every step of `scripts/release_run.py` passes: invite, sign-in, site registration, ownership proof, first sync, repeat sync, hosted search page, JSON search, Markdown search, installation diagnostics, disable and enable, removal |
| G2 | Isolation | Zero results from another site in any judged query run against either site; zero cross-workspace reads in `test_isolation.py` and the live run |
| G3 | Must-find queries | Every judged query with an expected page returns an expected page in the top five |
| G4 | Hybrid value | Hybrid retrieval is working (`mode: hybrid`), and at least one judged paraphrase finds an expected page in the top five where keyword search does not |
| G5 | No-answer queries | At most 1 in 10 queries with no right answer returns results (baseline: 1 in 10 on the portfolio, 0 in 10 on parthsoni.in) |
| G6 | Search latency | Hybrid p95 at most 300 ms and keyword p95 at most 50 ms over HTTP on this machine (baseline: hybrid p95 109 ms) |
| G7 | Sync duration | First sync of the 13-page site at most 120 s and of the 96-page site at most 15 min; repeat (unchanged) sync of the 96-page site at most 5 min |
| G8 | Embedding throughput | At least 0.5 passages per second (baseline: about 1 per second) |
| G9 | Resource use | At rest after indexing: `web` at most 400 MB, `worker` at most 400 MB, `embedder` at most 300 MB, `ollama` at most 2 GB, `db` at most 1 GB; no container restarts during the run |
| G10 | Failure drills | Each drill below recovers with the stated behaviour |
| G11 | Observability | Metrics cover the six signals below; the log and metrics checks find no tokens, site keys, hosts or query text |
| G12 | Restore | A dump restored into fresh volumes passes sign-in, site listing and hosted search, and keeps the same page and passage counts |
| G13 | Test suites | `make test` passes (backend, contract, frontend) |

Resource and sync budgets are ceilings chosen from the Phase 3 and 4 observations and the
Docker memory limit, not tuned to the release run.

### Failure drills (G10)

| Drill | Action | Required behaviour |
|---|---|---|
| Worker restart | Kill the worker container during a sync | The run resumes after its lease expires (at most 120 s) and finishes; no page is published twice; the queue shows no stuck run |
| Partial discovery | Covered by `test_ingest.py` (sitemap partially unreadable) and re-checked by the listed test names | Already published pages stay; removals are not applied from an incomplete listing |
| Model downtime | Stop `ollama` | Searches answer in keyword mode with `fallback` recorded; `/readyz` stays 200 and shows `model` not `ok`; after restart hybrid returns without a restart of `web` |
| Database unavailable | Stop `db` | `/healthz` 200, `/readyz` 503 with `database: unavailable`, API calls fail with a clean error; after restart everything recovers without restarting `web` |

### Observability signals (G11)

| Signal | Metric |
|---|---|
| Request latency | `sitemaprelay_http_request_duration_seconds` (histogram, by route template) |
| Error rate | `sitemaprelay_http_requests_total` by `status` class |
| Sync age | `sitemaprelay_site_oldest_successful_sync_age_seconds`, `sitemaprelay_sites_never_synced` |
| Retries | `sitemaprelay_sync_retried_runs_24h`, `sitemaprelay_sync_runs_finished_24h{status}` |
| Queue age | `sitemaprelay_sync_queue_oldest_age_seconds`, `sitemaprelay_embedding_queue_oldest_age_seconds` |
| Fallback volume | `sitemaprelay_searches_total{mode,fallback}` |

## Results

Run on 2026-12-03 with `scripts/release_run.py` against a fresh stack (`make release-up`), 49 recorded
checks, 0 failed. `make test`: 392 backend and 12 frontend tests pass.

| Gate | Result | Measured |
|---|---|---|
| G1 Critical workflows | Pass | Invite, sign-in, registration, DNS proof (real check against a stand-in DNS), first and repeat sync, hosted page, JSON and Markdown search, installation diagnostics, disable and enable, removal (search closed at once, no orphan rows, other site untouched) |
| G2 Isolation | Pass | 0 foreign pages across all judged queries on both sites; 0 cross-site results in cross queries |
| G3 Must-find | Pass | Site A 18/18, site B 29/29 in the top five |
| G4 Hybrid value | Pass | Both sites answered in hybrid mode; 10 paraphrase wins on each site where keyword missed |
| G5 No-answer | Pass | Site A 0/10, site B 1/10 (`how to train a puppy`) |
| G6 Latency | Pass | Hybrid p50 68 ms, p95 150 ms (67 requests); keyword p50 7 ms, p95 21 ms (54 requests) |
| G7 Sync duration | Pass | First sync: 9 s (13 pages), 144 s (96 pages); unchanged repeat sync of 96 pages: 102 s |
| G8 Embedding | Pass | 2,201 passages in 2,070 s = 1.06 per second |
| G9 Resources | Pass | At rest: web 103 MB, worker 105 MB, embedder 67 MB, ollama 368 MB, db 75 MB; no restarts |
| G10 Drills | Pass | Model stopped: keyword answers, `/readyz` 200 with `model: unavailable`, hybrid back after restart. Database stopped: `/healthz` 200, `/readyz` 503, search 503, recovered without restarting web. Worker killed mid-sync: second attempt finished, 96 pages before and after, 0 duplicates (220 s in total: lease 120 s plus the rest of the sync). Partial discovery: covered by `test_ingest.py` |
| G11 Observability | Pass | All six signals present; no site keys, queries, hosts or tokens in metrics or logs |
| G12 Restore | Pass | Dump (12.8 MB) restored into fresh volumes: account signed in with its password, site listed, 13 pages and 35 passages as in the source, judged query answered (keyword mode; the model was deliberately not started) |
| G13 Test suites | Pass | 392 backend, 12 frontend |

### What the run found (fixed before sign-off)

1. **`/readyz` reported `model: ok` while the model server was stopped.** The probe reused the 60 second revision cache. Now it asks the model server on every probe (result cached 10 s). Test: `test_readiness_notices_an_outage_even_after_a_recent_success`. The first model drill failed on this and was rerun after the fix.
2. **The `evaluate` command counted its benchmark queries as visitor searches**, inflating `searches_total` (67 `fallback="disabled"` entries remain from before the fix). It no longer counts. Test: `test_benchmark_runs_do_not_count_as_visitor_searches`.
3. **The run's own client signed in on every poll** and hit the sign-in rate limit (which is working as designed). Fixed in the script; the throwaway stack's attempt counters were cleared once.

### Known limits and observations

- **Search is degraded while a big site is being embedded.** On 2 CPUs, a visitor's query embedding waits behind bulk embedding and can time out (2 s); search then answers with keywords only (seen live: a natural-language question returned nothing). It recovers when the queue drains. A larger machine, a smaller batch, or a separate model instance for queries would remove it.
- The checks, latency and quality figures were measured before fixes 1 and 2; those fixes do not touch ranking. Drills and restore ran on the fixed build.
- The stack was one local machine with one owner per site and a stand-in for DNS. Real DNS, HTTPS, the worker firewall under a real network, and the production Docker host are untested (Phase 5B).
- The model drill and the restore were run keyword-only where noted; the restored stack did not run the model.
- The installation positive path (tags and proxy present) was not repeated in this run; it is covered by Phase 4 evidence and `test_agent.py`. Here the live sites correctly reported "not installed".
- Judged answers are our own, the 0.60 similarity threshold was tuned on the same queries, and restore time was not measured as a budget (12.8 MB dump, minutes).
- The metrics alert thresholds in the operator runbook are starting points, not tuned.
