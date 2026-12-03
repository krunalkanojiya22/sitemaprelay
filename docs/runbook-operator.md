# Operator runbook

For the person who runs the SitemapRelay stack. Service layout and the on/off switches are in
[operations.md](operations.md); this page is the order of work and what to do when something is wrong.
Everything here was exercised on the local stack except the parts marked **not yet run in production**.

## 1. First start

1. `make bootstrap` creates `.env` with a random database password and a metrics token.
2. `make model` downloads the pinned embedding model into its volume (needs internet, once).
3. `make up` builds and starts `db`, `web`, `worker`, `embedder` and `ollama`.
4. `make operator EMAIL=you@example.com` creates the platform operator; it asks for a password.
5. Check `curl localhost:8000/readyz`: `status` must be `ready` and `checks.model` should be `ok`.
   A model value other than `ok` does not stop the service. Searches use keywords only until it is fixed.

## 2. Invite a customer

```sh
docker compose exec web python -m app.cli provision-workspace --name "Customer" --owner-email owner@customer.example
```

The command prints a one-time invite link. Send it to the owner yourself (there is no email service).
The link works once and expires. If it is lost, create a new owner invitation from the dashboard's
Operator page and revoke the old one. Owners invite editors from their own workspace page and copy the link.

Lost password: confirm the person's identity yourself, then
`make reset-password EMAIL=... VERIFIED_BY="how you confirmed"` and send them the printed link.

## 3. Verify a website's DNS

The customer adds the TXT record shown in their dashboard (see the [customer runbook](runbook-customer.md)).
Nothing for you to do unless verification fails:

| Dashboard says | Meaning | Action |
|---|---|---|
| "DNS could not be checked. Try again shortly." | The stack could not reach its resolver | Set `DNS_NAMESERVERS` in `.env` to a resolver that works, `make up`, retry |
| "No TXT record was found at ..." / "The TXT record does not match at ..." | The record is missing, misspelled, or not visible yet | Ask the customer to check the name and value; DNS changes can take minutes; they press Check DNS record again |
| "The DNS challenge expired. Issue a new one." | The record was not added within 72 hours | The customer chooses **Issue new record** and adds the new value |
| "This origin is active in another site. Ask the platform operator for help." | One active site per origin across all workspaces | Decide with both parties; the current holder removes or disables it, then the other verifies |

Local proof without real DNS: `scripts/stub_dns.py` (used by `make release-up`) serves the challenge record
to a local stack. Never point production at it.

## 4. Watch the first sync

A new site syncs by itself after verification. The site page shows the run, its counts and any skipped
or failed pages. Embeddings follow at about one passage per second on a laptop (a 96-page site took about 20 minutes).
Until the queue is empty, searches may answer in keyword mode; this is normal.

## 5. Installation help

See [installation.md](installation.md). The "Check installation" button reports, in order: homepage tags,
the method, same-origin endpoint, documentation link, the route itself, content type, and that results
belong to the site. Its messages say what to change. To check from the stack's side only, run
`docker compose exec web python -m app.cli check-installation --site-key sk_...`.

## 6. Monitoring

`GET /metrics` exists only when `METRICS_TOKEN` is set, and needs `Authorization: Bearer <token>`.
It is served by the same port as the app; do not expose it publicly (see Deployment). Series
and suggested starting alert thresholds (starting points, not yet tuned in production):

| Signal | Series | Look into it when |
|---|---|---|
| Request latency | `sitemaprelay_http_request_duration_seconds` | hybrid search p95 over 300 ms for 10 minutes |
| Error rate | `sitemaprelay_http_requests_total{status="5xx"}` | more than 1% of requests for 5 minutes |
| Sync age | `sitemaprelay_site_oldest_successful_sync_age_seconds` | over 3 days (syncs run daily); `sitemaprelay_sites_never_synced` above 0 for a day |
| Retries | `sitemaprelay_sync_retried_runs_24h` | several per day, or `sitemaprelay_sync_runs_finished_24h{status="failed"}` above 0 |
| Queue age | `sitemaprelay_sync_queue_oldest_age_seconds`, `sitemaprelay_embedding_queue_oldest_age_seconds` | over 10 minutes (sync) or 1 hour (embedding) |
| Fallback volume | `sitemaprelay_searches_total{fallback!="none"}` | rising while `sitemaprelay_model_up` is 0 |

Logs hold one line per request with the route template, status and time, never the query, site key
or token. Read them with `make logs`.

## 7. Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| `/readyz` 503, `database: unavailable` | Database container stopped | `docker compose start db`; the web service reconnects by itself |
| `/readyz` 503, `schema: unavailable` | Code is newer than the database | `docker compose up migrate` then `docker compose restart web` |
| `model` is not `ok`, searches use keywords | `ollama` stopped, model missing, or wrong revision | `docker compose start ollama`; `make model` if missing. The reported reason is in `model` |
| Sync stuck as running | Worker was killed | The run is taken over after its 2 minute lease; check `docker compose ps worker` |
| Sync "partial" | Part of the sitemap could not be read | Open the site's run details. Nothing is removed from an incomplete listing. Fix the sitemap, or wait for the next run |
| Hosted search slow | Model cold start after a restart | The first query after a restart is slow; check `sitemaprelay_model_up` |
| Many "rate limited" answers | One caller or proxy | Customers behind a shared proxy share one allowance; raise `SEARCH_LIMIT_PER_CALLER` |

To pause indexing, invitations or hybrid search independently, see operations.md.

## 8. Backups and restore

Back up the database (the model volume can be downloaded again):

```sh
make backup                      # writes backups/sitemaprelay-<time>.dump and checks it can be listed
```

Prove a backup before you need it: `make restore-check DUMP=backups/<file>.dump` restores it into a
second stack on port 8031 with fresh volumes (database and web only, keyword search; `RESTORE_WITH_MODEL=1` also starts the model). Sign in there with a real account, list sites, run a search,
then `./scripts/restore_check.sh backups/<file>.dump down` to remove it.
Keep dumps off the machine they came from. A dump holds password hashes and verified-site data; protect it like the database.

To restore into the real stack after data loss: stop `web`, `worker` and `embedder`, restore with
`pg_restore --clean --if-exists --no-owner` into the empty database, run `docker compose up migrate`, start the
services again. Everything written after the backup is lost, so write down the time of the dump.
Search pages and embeddings come back with the dump; a new sync refreshes content.

## 9. Deployment (**not yet run in production**)

This section is the plan for the production pilot; nothing here has been applied.

- `APP_ENV=production`, an `https://` `PUBLIC_ORIGIN`, and `FORWARDED_ALLOW_IPS` set to the TLS proxy address.
- Publish only the `web` port behind the proxy. Block `/metrics` at the proxy (or leave `METRICS_TOKEN` empty and scrape from inside the network).
- Pin the application image and the model digest; keep persistent volumes for `db-data` and `ollama-models`.
- Before applying a migration: take a backup, run `make restore-check` on it, record whether the previous image
  can run on the new schema. If it cannot, rolling back means restoring the backup, which loses later writes.
- After deploying: `/readyz`, then the homepage-to-source check over HTTPS, then watch one scheduled refresh.
- Independent kill switches if something overloads: `SCHEDULING_ENABLED=false` (stop daily syncs) and
  `HYBRID_ENABLED=false` (keyword only).

Access to Dokploy and GitHub for deployment needs the owner's explicit permission first.
