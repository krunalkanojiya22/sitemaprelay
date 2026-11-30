# Website onboarding and indexing

## Ownership

Registering a site issues a DNS TXT challenge:

| Field | Value |
|---|---|
| Name | `_sitemaprelay.<hostname>` |
| Value | `sitemaprelay-verification=<token>` |
| Lifetime | 72 hours, renewable |

Nothing is crawled until the primary hostname is verified. Each additional hostname (www, a
blog) needs its own record. Only one site per origin can be active across all workspaces; a
second claimant gets `origin_taken`, which the operator resolves.

## Lifecycle

| Status | Meaning |
|---|---|
| `pending_verification` | Registered; waiting for DNS proof |
| `active` | Verified; synced daily and on request |
| `disabled` | Syncs stopped; indexed pages kept; can be re-enabled |
| `deleting` | Retired at once; the worker removes the data |

Disabling, deleting, changing the origin or sitemap, and changing verified hostnames raise
the site's *generation*. A job started under an older generation cannot write. Changing the
origin also drops all indexed content and requires verification again.

Phase 3 public search must serve only `active` sites; that check is not built yet because
there is no public search.

## The one fetch path

`app/crawl/fetch.py` is used for robots.txt, sitemaps and pages (and later diagnostics):

- https on port 443 only; no credentials in URLs; no cookies, proxies or auth headers.
- The hostname must be verified for the site, on every redirect hop.
- Every DNS answer must be a public address. The connection goes to the checked address,
  while TLS and the Host header use the hostname, so DNS rebinding cannot redirect it.
- One deadline covers lookup, redirects and body. Size limits apply to compressed and
  decompressed bytes.

The worker's network namespace also has a firewall (`docker/worker-firewall`) that allows
only DNS through Docker, PostgreSQL on attached networks, and HTTPS to public IPv4 addresses.

## Discovery

The configured sitemap, else `Sitemap:` lines in robots.txt, else `/sitemap.xml`. Indexes
and gzip are supported. Discovery is **incomplete** if any sitemap cannot be fetched or
parsed, is off the verified hosts, or a limit is reached; an empty sitemap for a site that
had URLs is also treated as incomplete. Pages are removed for dropping out of the sitemap
only after complete discovery. XML with a DTD is refused.

## What happens to a URL

| Result | Cases | Published copy |
|---|---|---|
| Indexed | 200 HTML with readable text; 304 | updated or kept |
| Skipped | 401, 404, 410, noindex, robots disallow, off-scope redirect or canonical, not HTML, too large, no text | removed |
| Failed | timeout, network or DNS error, blocked address, 403, 429, 5xx, unreadable robots.txt, extraction error | previous copy kept |

- A page is identified by its canonical URL, which must be on a verified hostname. Several
  sitemap URLs can share it; the page stays while any of them is eligible. If the canonical
  URL is itself listed and skipped, aliases cannot bring it back.
- `nosnippet` and `max-snippet` are stored as the page's excerpt limit for Phase 3.
  Elements marked `data-nosnippet` are not stored at all.
- Passages are split by heading. Unchanged passages keep their identity; only new ones are
  queued in `embedding_tasks`.
- Counters in sync history count **sitemap URLs**, not pages. `unchanged` is part of `indexed`.
- A sync is *successful* only if discovery was complete and no URL failed.

## Jobs

One queued or running sync per site. Daily scheduling, repeatable manual requests, a 120 s
lease renewed before each request, and recovery of abandoned runs. A run is retried up to 3
times (after 60 s, then 240 s) when no sitemap can be read or it hits an internal error;
individual page failures wait for the next sync. A worker shutting down returns its run.

## Limits (pilot defaults)

| Limit | Value | Setting |
|---|---|---|
| Sites per workspace / hostnames per site | 20 / 5 | `MAX_SITES_PER_WORKSPACE`, `MAX_HOSTS_PER_SITE` |
| Sitemap URLs / sitemap files / index depth | 5000 / 200 / 3 | `CRAWL_MAX_*` |
| Sitemap size after expansion / page size | 10 MB / 2 MB | `CRAWL_MAX_SITEMAP_BYTES`, `CRAWL_MAX_PAGE_BYTES` |
| robots.txt size | 512 KB | fixed |
| Request deadline / redirects | 20 s / 5 | `CRAWL_TIMEOUT_SECONDS`, `CRAWL_MAX_REDIRECTS` |
| Concurrency per host | 1 (one worker, sequential) | fixed |
| Delay between requests to a host | 0.5 s, or robots Crawl-delay up to 10 s | `CRAWL_DELAY_SECONDS` |
| Passage length / passages per page | 1500 characters / 100 | fixed |

Compose passes only the switches in `.env.example` to the containers; to change a limit, add
the variable to `compose.yaml`.

## Switches

| Setting | Effect when `false` |
|---|---|
| `ACTIVATION_ENABLED` | No new verification or re-enabling |
| `SCHEDULING_ENABLED` | No daily syncs; manual syncs still run |
| `CRAWL_ENABLED` | Worker runs no syncs (it still removes deleted sites) |

After changing extraction code, raise `EXTRACTOR_VERSION` so the next sync re-reads every page.
