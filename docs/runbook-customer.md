# Customer runbook

For the owner or editor of a website that uses SitemapRelay. No server access to SitemapRelay is needed.
The operator's side is in the [operator runbook](runbook-operator.md); the copy-and-paste snippets are in
[installation.md](installation.md); how pages are chosen is in [indexing.md](indexing.md).

## 1. Get in

Your operator sends you a one-time invite link. Open it, choose a name and a password (at least 12
characters) and you are signed in. The link works once. If it expired or stopped working, ask for a new one.
Owners can invite editors from the workspace page and copy the link to send it. Editors manage all sites in
the workspace. If you forget your password, ask the operator; they confirm who you are and send a reset link.

## 2. Add your website

1. On **Websites**, choose **Add website** and enter your origin, for example `https://www.example.com`.
   It must be public `https`. A sitemap address is optional; without one we use the `Sitemap:` line in
   `robots.txt`, then `/sitemap.xml`.
2. The site stays *pending* until you prove you own it. Add the TXT record shown on the site page:
   name `_sitemaprelay.<your host>`, the exact value shown. Press **Check DNS record**.
3. DNS changes can take a few minutes. "No TXT record was found" or "does not match" means the record is
   missing or not visible yet; check the name and value, wait, press **Check DNS record** again. The challenge is valid for
   72 hours; after that, choose **Issue new record** and use the new value.
4. When verification passes the site becomes active and the first sync starts at once.

## 3. What gets indexed

Only pages listed in your sitemap on verified hostnames. Your `robots.txt` is respected. A page is left out (and removed
if it was there) when it answers 401, 404 or 410, carries `noindex`, is disallowed by `robots.txt`, redirects or
points its canonical link to another site, is not HTML, is too large, or has no text. A page that fails temporarily
(timeouts, 5xx, 429) keeps its previous copy. The site page lists every page's state and the reason, so you can see
why something is missing.

To keep a page out: add `noindex`, disallow it in `robots.txt`, or remove it from the sitemap. To keep text out of
excerpts: use `nosnippet` or `max-snippet`, or mark the element `data-nosnippet`; the text is then not stored.

Syncs run about once a day; **Sync now** starts one. Changes appear after the sync finishes. Search results may use
keywords only while page meaning (embedding) catches up; this takes about a minute per 60 passages.

## 4. Search for your visitors

Every active site has:

- a hosted page at `/search/<site key>` on the SitemapRelay address,
- a JSON API at `/api/public/sites/<site key>/search?q=...`,
- a Markdown answer for software agents at `/api/public/sites/<site key>/agent-search?q=...`.

The site key is public. Results contain only your pages.

## 5. Let agents find your search

Add the discovery tags to your homepage and route `/.well-known/search` on your own domain to SitemapRelay's
Markdown search. The site page gives the exact snippet for a plain HTML head, a Next.js route, or an nginx rule,
with your site key filled in. Details and the safe-proxy settings: [installation.md](installation.md).
Use **Check installation** afterwards. It reads your homepage tags, then calls only
`https://<your origin>/.well-known/search` and says which step failed:

| Message says | Do this |
|---|---|
| tags missing or incomplete | Put the four `agent:` meta tags in the server-rendered `<head>` of the homepage |
| endpoint is on another origin | The `agent:endpoint` must be on your own domain, not on SitemapRelay's |
| route did not answer / wrong content type | The proxy rule is missing or points at the wrong address; compare with the snippet |
| results are not pages of your site | The proxy is using another site's key |
| redirected | The route must answer directly; remove redirects (trailing slash, http to https) |

Whether a given AI assistant will use these tags on its own is not something we can promise; a compatible
agent that starts from your homepage can.

## 6. Pause or remove

**Disable website** closes public search at once and keeps your data; **Enable** brings it back and syncs. **Delete website**
closes public search at once and removes the indexed pages in the background. Your DNS record and proxy rule are yours
to remove; with the site disabled or deleted, `/.well-known/search` answers "not found".

## 7. When something looks wrong

| You see | Try |
|---|---|
| Site stays pending | The TXT record (section 2) |
| First sync says partial | Open the run: part of the sitemap could not be read. Fix the sitemap and press **Sync now** |
| A page is missing | Look it up on the site page; the reason is listed (section 3) |
| Search finds nothing for a new page | Wait for the sync and embeddings to finish; check the page is in the sitemap |
| Many searches answer "rate limited" | Many visitors share one address behind your proxy; tell the operator |
