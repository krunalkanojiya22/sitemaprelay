# Phase 2 exit evidence (2026-11-30, local)

Exit criterion: a verified site can index and refresh eligible pages reliably.
**Met against fixture websites. Not yet shown against a real verified website** (see below).

## Commands and results

| Check | Result |
|---|---|
| `make test`: Ruff, pytest | 292 passed |
| `make test`: stale types, ESLint, typecheck, Vitest, build | passed; 8 frontend tests |
| Upgrade of the running stack | `0002_identity` to `0003_sites` applied |
| Worker firewall | database and public 443 open; private, link-local, host, Ollama, web, port 80, 53 and 22 refused |
| Real fetch from the worker | `https://example.com/` 200 with certificate checked against the hostname; a name resolving to loopback refused; a wrong-host certificate refused |
| Real DNS lookup | missing TXT record refused activation |
| Real worker run | `example.com` has no sitemap: reason shown, retry scheduled |

## Required checks (automated, fixture web)

The fixtures replace only name resolution and the socket; the production fetch policy runs.

- Verification: success queues one initial run (also under simultaneous requests); missing,
  wrong, wrong-host and expired proof do not activate.
- Disable, delete and cancel during an active run publish nothing further.
- Simple, nested, compressed, incomplete, hostile and oversized sitemaps; rate limits;
  network failures; private and out-of-scope destinations.
- Worker lost mid-run: lease recovery, the old worker refused, counts consistent.
- Repeat sync leaves content intact; edits replace text; deletions and exclusions remove it;
  partial discovery keeps entries; aliases; two sites stay separate; cross-site database
  references are rejected.

## Browser walkthrough (separate throwaway stack, since removed)

Add website, DNS instructions, failed check, live sync status, URL reasons, canonical
grouping, retry, disable and delete. To reach the sync screens, `example.com` was marked
verified directly in the throwaway database, and the populated results came from a
**simulated** in-memory website. The walkthrough found that the site list did not refresh
during deletion; this was fixed afterwards and not re-walked.

## Outstanding

- No real website has been verified by DNS and indexed. Phase 4 plans this for the pilot.
- A killed worker container was not exercised; recovery is tested in-process.
- Extraction quality has not been judged on real pages.
- IPv6-only websites cannot be crawled (the worker has no IPv6 route).
- Keyword vectors use the English configuration.
- A URL that redirects within the site is indexed under its final or canonical URL.
- Dashboard screens have no component tests.
