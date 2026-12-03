# SitemapRelay v1 development plan

## Release outcome

An invited workspace owner registers and verifies a public website, adds its sitemap, and sees indexing progress. The site receives a hosted search page, a public JSON search API, and an installation panel. The panel supplies a proxy route for the customer's `/.well-known/search` and discovery tags for the site's HTML head. A compatible agent starts at the customer's homepage, discovers that route, and receives Markdown excerpts with links to original pages. Pilot site is krunalkanojiya.com.

The dashboard is invite-only. Search is public for active, verified sites. V1 covers sitemap-listed public HTML, keyword and semantic retrieval, and cited search results. Billing, public signup, private content, link-following, generated answers, HTTP QUERY, and the visitor widget are deferred.

Use React, TypeScript, Vite, Tailwind for layout, and shadcn/ui for all interface components. Use FastAPI, Pydantic, SQLAlchemy, Alembic, HTTPX, Trafilatura, PostgreSQL with pgvector, and Ollama. Serve the built UI and API from a single origin. Run the worker, database, migration job, and Ollama in Docker Compose. Build and verify the complete flow locally before starting the production rollout.

This plan expands the five phases in the private SaaS HLD and LLD. The work packages below define the build order and evidence to collect at each phase exit.

## Dependency order

| Phase | Work packages | Prerequisites | Exit |
|---|---|---|---|
| 1. Platform and accounts | 1A Compose and contracts, 1B identity and dashboard | Local Docker | Invited user completes sign-in and workspace isolation checks pass |
| 2. Website onboarding and ingestion | 2A site lifecycle, 2B discovery and jobs, 2C indexing and sync UI | Phase 1 | A verified site can index and refresh eligible pages reliably |
| 3. Visitor search | 3A keyword search and hosted page, 3B semantic retrieval | Phase 2 | Relevant site-scoped search works with and without Ollama |
| 4. Agent installation | 4A Markdown API and snippets, 4B installation diagnostics and pilot | Phase 3 | Discovery starts at the pilot homepage and ends with a valid source link |
| 5. Release and pilot | 5A local release candidate, 5B authorized production rollout | Phase 4 | Local release gates pass and production repeats the customer journey over HTTPS |

Use one developer for Phase 1. Once each OpenAPI contract is agreed, frontend screens can proceed alongside the corresponding API or worker using generated TypeScript types and contract-valid fixtures. Keep site lifecycle and write-side indexing under one backend owner. Assign a separate release review for workspace isolation, crawl restrictions, and the installation path.

## Phase 1 — Platform and accounts

### 1A. Compose and API contract

- Establish frontend, API, worker, migrations, fixtures, and docs in the SitemapRelay folder. Define local commands for bootstrap, test, and clean-stack startup.
- Compose starts Postgres with pgvector, runs migrations once, and starts web/API and worker after their dependencies are ready. Add official Ollama image, persistent model volume, and internal-only network access. Keep crawl processing disabled until Phase 2.
- Implement `/healthz` for process liveness and `/readyz` for database and schema readiness. A model outage must allow keyword service to remain ready.
- Commit one authoritative OpenAPI contract. Define access rules, response fields, nullable and empty states, status enums, pagination, and errors for each phase before its consumers implement it. Generate TypeScript types and validate actual API responses and fixtures against the schema. Add an additive-change policy and version breaking public changes.
- **Verify:** Start with disposable empty volumes, confirm migration order, restart the stack, run backend tests and frontend lint, typecheck, and build. Check the frontend fallback does not catch API or well-known routes. If startup fails, restore the known-good Compose configuration and retry against disposable data.

### 1B. Identity, roles, and dashboard

- Bootstrap the first platform operator via CLI. Provision a workspace and issue a copyable one-time owner invite. Owners issue member invites, manage roles and membership, and can revoke unused invites. Add workspace selection for users with multiple memberships.
- Store hashed invitation and session tokens. Bind invitations to the intended email and role. Redeem atomically. Require an existing account to authenticate as the invited identity. Hash passwords with Argon2id. Rotate sessions on sign-in and revoke on sign-out. Protect state changes with CSRF controls, set production Secure cookies, and rate-limit authentication.
- Define the role matrix. Operator provisions workspaces. Owner manages membership and sites. Editor manages sites within their authorized workspace scope. Specify whether editor assignments are per site before finalizing the schema. Protect the last owner, enforce backend permissions on every route, and audit membership and ownership changes. Define a verified, operator-assisted recovery flow for the invite-only pilot and invalidate existing sessions after password reset.
- Build shadcn/ui sign-in, invite redemption, workspace selection, member management, and site list shell. Cover expired invites, session expiry, forbidden actions, empty lists, and loading feedback.
- **Verify:** Two independent workspaces, expired and revoked invites, simultaneous invite redemption, logout, last-owner protection, and cross-workspace list and mutation checks. Disable invite issuance if necessary while resolving identity faults.

## Phase 2 — Website onboarding and ingestion

### 2A. Domain ownership and publication

- Add a canonical HTTPS site origin, optional explicit sitemap URL, opaque site key, and site lifecycle controls. Enforce public site-key uniqueness and unique active verified origins in Postgres. Use site-scoped composite foreign keys across sources, pages, passages, and embeddings. Issue an expiring DNS TXT challenge tied to the registered hostname. Store verified hosts and require separate verification for additional hosts.
- Verify ownership before queuing the first crawl or opening public search. Reverify origin changes. Make disablement close public retrieval and stop jobs immediately. For deletion, retire public access first and clean up site data asynchronously.
- Add the shadcn/ui setup form, DNS instructions, copy controls, verification feedback, and lifecycle actions. Audit activation and shutdown.
- **Verify:** Successful verification queues one initial run. Invalid, expired, or wrong-host proof does not activate a site. Site disablement takes effect during an active run. Pause activation if ownership checks regress.

### 2B. Sitemap discovery and durable worker

- Prefer the configured sitemap. Otherwise read sitemap declarations in robots.txt, then try `/sitemap.xml`. Support sitemap indexes and gzip, with explicit limits on depth, URLs, redirects, bytes after expansion, response time, and per-host concurrency. Record whether discovery is complete.
- Use one restricted fetch path for sitemap, robots, page, and later diagnostic requests. Enforce verified hostname and public-address policy at connection time and across redirects. Restrict worker network access and fetch without credentials. Disable external XML entity resolution. Use the same policy in tests and production.
- Use a Postgres job queue with one active sync per site, repeatable manual requests, daily scheduling, lease expiration, bounded retries, and cancellation. Prevent stale or superseded jobs from publishing data. Record progress and a safe, actionable failure reason.
- **Verify:** Fixtures cover simple, nested, compressed, and incomplete sitemaps, rate limits, network failures, and out-of-policy destinations. Stop and restart a worker mid-run, then confirm lease recovery and consistent counts. Pause scheduling to isolate ingestion failures while keeping existing results available.

### 2C. Extraction, indexing, and sync history

- Extract main text, title, and headings with Trafilatura. Apply robots rules, noindex, and excerpt restrictions. Normalize source URLs, deduplicate eligible approved canonical URLs, split passages by heading, and enforce page, passage, and excerpt bounds.
- Use HTTP validators and content hashes. Write page updates and keyword passages together. Queue changed passages for embeddings. Reconcile sitemap removals after complete discovery. Remove confirmed 404/410 and excluded pages. Preserve the last eligible copy on temporary fetch failure. Track canonical aliases so retiring one source cannot remove a page still represented by another eligible source.
- Build sync status and history with discovered, indexed, skipped, and failed counts, last successful sync, and manual retry. Define whether counters represent source URLs or canonical pages and label them accordingly.
- **Verify:** A repeat sync leaves unchanged content intact. Edits replace old excerpts. Deletion and exclusions remove results as specified. Partial discovery preserves prior entries. Disabled sites and stale jobs cannot publish. If extraction quality regresses, pause syncs and replay after correction.

## Phase 3 — Hosted search and Ollama

### 3A. Keyword search, JSON, and hosted page

- Implement `GET /api/public/sites/{siteKey}/search` and `/search/{siteKey}`. Resolve the active site by key before retrieval. Bound the trimmed query to 256 characters and result count to 20. Document 404, 422, 429, and 503 behavior, empty results, and per-site and caller rate limits.
- Use weighted Postgres full-text search over title, headings, and body. Return one result per canonical page with title, URL, permitted excerpt, last-indexed time, and a stable ranking tie-break. Treat titles and excerpts as text and constrain link destinations to eligible URLs.
- Use shadcn/ui for the search form, result cards, skeletons, empty and error states. Support keyboard navigation and a shareable query URL.
- **Verify:** Exact terms, empty and invalid queries, inactive sites, no-result and first-index states, duplicate passages, excerpt restrictions, and two unrelated corpora. Roll back public UI and API together if the contract changes incompatibly.

### 3B. Semantic retrieval and fallback

- Pin an embedding model and record model ID, revision, and dimension. Persist model files in Ollama's volume. Bootstrap model download locally and keep Ollama private. Begin with one embedding worker and backfill published passages.
- Reject stale embedding writes after a page changes. Serve one active model configuration. Use exact cosine ranking within the selected site and combine keyword and vector rankings with reciprocal rank fusion. Keep search available during partial embedding coverage, timeouts, or Ollama failure. Record the active retrieval mode and fallback counts.
- Collect a judged query set from the portfolio with exact terms, natural-language questions, and expected empty cases. Compare keyword and hybrid top-five success. Measure p50 and p95 query latency during idle and active sync, indexing duration, and model CPU and memory.
- **Verify:** Stop Ollama during live searches, restore it, and verify fallback and recovery. Check changed content cannot surface through old vectors. If hybrid search misses its gate, disable hybrid serving and investigate while keyword retrieval remains available.

## Phase 4 — Customer installation and agent discovery

### 4A. Markdown and generated install snippets

- Add `GET /api/public/sites/{siteKey}/agent-search?q=…` using the same retrieval service, rate limits, and site activation behavior. Return `text/markdown; charset=utf-8` on success. Escape Markdown structure in retrieved text and include canonical links and bounded excerpts.
- (Changed 2026-12-01: the portfolio is a static export served by nginx, so its pilot uses the nginx rule; see `docs/phase-4-evidence.md`.) Build the shadcn/ui installation panel with a Next.js server-route snippet for the portfolio pilot, a generic reverse-proxy example, and HTML head tags for `agent:endpoint`, `agent:method`, `agent:instructions`, and `agent:documentation`. Fill in the actual SaaS base URL, public site key, verified customer origin, and documentation URL.
- The customer route fixes its upstream and site key in server configuration. It sends only the encoded query, bounds the wait, preserves status and content type, and omits credentials. Send no-store headers on public search responses and carry that policy through the customer proxy so exclusions and disablement take effect on subsequent requests. The agent-facing URL remains on the customer domain.
- **Verify:** Install the two snippets on the local portfolio copy. Validate encoded queries, upstream timeout behavior, empty results, and status handling. Ensure disabling a site also disables its Markdown API. If necessary, withdraw the install template and keep hosted search accessible.

### 4B. Installation diagnostics and pilot walkthrough

- Fetch the site's public homepage through the restricted fetch path. Check server-rendered tags, the GET method, same-origin endpoint, expected query placeholder, and documentation URL. Call the advertised route and validate status, content type, and canonical link ownership. Only call the verified origin at the exact well-known path, with bounded response size and time. Validate documentation and result URLs without fetching them. Show installation status, last checked time, and actionable errors.
- Use a compatible test client that starts with the homepage URL alone. It must discover the route, submit a judged portfolio query, and identify a correct original source. Repeat against a second site to verify index isolation. Index the real public pilot sitemap from the local stack. Use controlled DNS and HTTP fixtures for local proof and diagnostic tests, and verify the route and tags against a local copy of the portfolio. Leave changes to the live portfolio for the authorized production phase.
- **Verify:** Save the discovery-to-source trace and negative cases for missing tags, wrong site mapping, unexpected content type, and unavailable upstream. Describe the tested client and protocol in pilot documentation. Automatic adoption by ChatGPT and Claude remains unverified.

## Phase 5 — Local release candidate and production pilot

### 5A. Local release candidate

- Run from fresh Compose volumes. Exercise invite, sign-in, site registration, proof, first and repeat sync, hosted search, Markdown search, installation diagnostics, updates, exclusion and removal, and deactivation. Run the authorization and two-workspace tests across all private surfaces.
- Simulate worker restart, partial discovery, model downtime, and database unavailability. Check that jobs recover, published results follow the intended failure rules, and readiness reports actual service state.
- Verify logs and metrics cover request latency, error rate, sync age, retries, queue age, and fallback volume. Keep tokens, credentials, and raw query strings out of default logs. Validate backups by restoring to a fresh stack and exercising account, site, and search paths against the restored state.
- Record local hardware, dataset size, embedding model, and the benchmark methodology. Set pilot thresholds before the release run. Proposed gates are all critical workflows passing, zero cross-workspace or cross-corpus results, every agreed must-find query returning a relevant page in the top five, working hybrid retrieval with a judged paraphrase that finds a relevant page in the top five where keyword search misses it, and latency, refresh duration, and resource use within budgets chosen from the baseline. Record those budgets and measured values in the release checklist.
- Prepare operator and customer runbooks covering model initialization, invitations, DNS verification, installation, troubleshooting, deployment, and restore. If any gate fails, fix and repeat the relevant check before production.

### 5B. Production rollout after local sign-off

- Obtain explicit permission before accessing Dokploy or GitHub. Prepare production Compose settings, persistent volumes, TLS, secrets, backup destination, monitoring thresholds, and pinned application and model versions. Expose only the web/API service.
- Before applying migrations, verify a recent restorable backup and record the rollback decision for schema changes. Deploy the pilot, verify readiness, repeat the homepage-to-source check over HTTPS, and observe a scheduled refresh, resource usage, and fallback behavior.
- Use the known-good image when schema compatibility permits. Otherwise follow the migration recovery plan. Treat backup restoration as a recovery decision with a documented data-loss window. Turn off scheduled refresh or hybrid retrieval independently if either overloads the deployment.
- **Exit evidence:** Passing local release checklist, measured search and sync baselines, successful restore, public HTTPS installation trace, and a recorded first scheduled production refresh.

## Execution and review

Keep each work package independently reviewable. At each exit, record commands run, evidence, and outstanding failures. For a contract change, update the schema first, regenerate frontend types, verify provider and consumer behavior, then update fixtures and documentation. For a phase change, record the reason, affected dependencies, and revised acceptance checks before starting the moved work.

Before implementation, resolve editor scope and confirm the Phase 1 authentication and recovery flows. During implementation, record capacity limits and benchmark targets before release testing. Production access and changes to the live portfolio require their own authorization. This document is a plan. Implementation, runtime validation, and rollout are pending.
