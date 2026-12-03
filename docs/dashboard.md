# Dashboard

The web dashboard is a React app served by the `web` service. This page explains how its screens
get their progress information. The contract is `contracts/openapi.yaml` (`getOverview`, and the
`progress` and `installation` fields of `SiteDetail`).

## Screens

| Screen | Path | What it shows |
|---|---|---|
| Overview | `/w/<workspace>` | Four tiles (websites, pages, smart-search coverage, searches in 7 days), a "Now running" panel with a progress bar per running job, and every website with its health |
| Websites | `/w/<workspace>/sites` | One row per website: health, progress, pages, installation state, last sync. **Add website** opens a dialog |
| Website | `/w/<workspace>/sites/<id>` | Header with actions, a five-step pipeline strip (Verified, Read, Smart search, Searchable, Installed), and tabs: Overview, Pages, Syncs, Install, Settings. The tab is kept in `?tab=` so a link opens the same tab |
| Members | `/w/<workspace>/members` | Owners only |
| Jobs | any page | The **Jobs** button in the sidebar (or top bar on phones) opens a drawer of running jobs; it shows a spinner and a count while something runs |

The sidebar shows on wide screens. On narrow ones a top bar holds the Jobs button and a menu.

## How progress is computed

`GET /api/workspaces/{id}/overview` returns totals and one summary per website. Each summary and
each `SiteDetail` has a `progress` block:

- `stage`: `not_started`, `queued`, `crawling`, `embedding`, `ready` or `disabled`.
- `crawl`: URLs handled out of URLs found by the latest sync.
- `embedding`: passages with a current vector out of all passages, plus `per_second` and
  `eta_seconds`.

`per_second` is the number of vectors the embedder created over the last 90 seconds, divided by the
time that window covers (all websites, because the embedder is shared). It is `null` until three vectors
exist in the window. `eta_seconds` is this website's missing passages plus the queued passages
older than its oldest one, divided by that rate. That makes it an estimate: it assumes the rate stays
the same, and it is `null` when the rate is unknown.

`health` is `working` while a stage is queued, crawling or embedding; `attention` when the last sync
failed or was partial, or the installation check failed; `inactive` when the site is not active; and
`ok` otherwise.

## Live updates

The dashboard polls. One overview request per workspace is shared by every screen: every 3 seconds
while any website is working, every 20 seconds otherwise. A website page also refetches its own detail
every 3 seconds while its job runs. When a website goes from working to healthy (or to attention) a
toast says so. There is no push channel yet; polling is cheap for the 20-website limit per workspace.

## Tests

- Backend: `backend/tests/test_progress.py` (stages, counts, estimate, health, totals, isolation)
  and the route entry in `test_isolation.py`.
- Frontend: `lib/progress.test.ts` and `lib/pipeline.test.ts` (time-left wording, percentages,
  pipeline steps); the overview fixture is checked against the contract in both suites.
- Screens themselves have no automated component tests. They were checked by hand in a browser
  against the release stack, including a phone-width view; the running-job states were checked
  with simulated responses because a real embedding run needs the model.
