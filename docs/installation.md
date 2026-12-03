# Agent installation

An agent that starts at a customer's homepage reads discovery tags, calls a route on the
same domain and gets Markdown excerpts with links to the original pages.

```
homepage tags ──> https://customer/.well-known/search?q=… ──> customer proxy
                  ──> /api/public/sites/{siteKey}/agent-search ──> Markdown
```

## Markdown API

`GET /api/public/sites/{siteKey}/agent-search?q=…&limit=5` uses the same retrieval,
activation rule and rate limits as the JSON search and answers
`text/markdown; charset=utf-8` with `Cache-Control: no-store`. Errors stay JSON. All
website text and the query are escaped, so they cannot add headings, links, images, HTML or
code blocks. Excerpts are labelled as quoted content, not instructions; an agent must still
treat them as untrusted data.

## Installing

The dashboard's **Agent installation** panel fills in the values:

1. **Discovery tags** in the homepage head, rendered by the server: `agent:endpoint`,
   `agent:method`, `agent:instructions`, `agent:documentation`.
2. **One proxy** for `/.well-known/search`:
   - *Next.js server route* (`app/.well-known/search/route.ts`). Not for `output: 'export'`.
   - *nginx rule* inside `server { }`. For static sites, and as the generic reverse proxy.

Both fix the upstream address and site key, forward only the query, send no cookies or
credentials, wait at most about 8 s, pass on status and content type, and set `no-store`
so that disabling a site or excluding a page takes effect on the next request. A hung
upstream gives 502 (Next.js) or 504 (nginx).

Set `PROXY_UPSTREAM_ORIGIN` if customer proxies must reach this service at an address other
than `PUBLIC_ORIGIN`. nginx resolves the upstream name when it starts: reload it if the
address changes. To withdraw an installation, remove the tags and the proxy rule; hosted
search keeps working.

`/docs/agent-search` on this service is the public documentation the tags point to.

## Checking

**Check installation** (or `python -m app.cli check-installation --site-key …`) fetches the
homepage through the restricted fetch path, checks the four tags, then calls only
`<origin>/.well-known/search` with a page title as the query: no redirects, 10 s, 128 KB.
Result links must be pages in this site's index, which detects a wrong site key. Addresses
found in the tags are compared, never fetched. The last result is stored; changing the
origin clears it. Limit: 10 checks per site per 15 minutes.

The check runs in the web service, which applies the same address rules as the crawler but
does not have the worker's network firewall.

## Test agent

```sh
python3 scripts/agent_client.py https://customer.example "a question" [--expect URL]
```

It starts from the homepage alone and ends by opening a source link. `--map
https://customer.example=http://localhost:8088` points it at a local copy before going live;
`check-installation --via http://host:port` does the same for the diagnostics.

**Tested client:** `scripts/agent_client.py` only. No claim is made that ChatGPT, Claude or
other products discover or use these tags.

## Limit to plan for

All of one customer's agent traffic reaches this service from the customer's proxy, so it
shares the per-caller limit (60 per minute by default, `SEARCH_LIMIT_PER_CALLER`).
