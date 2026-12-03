# Operations

## Services

| Service | Role | Network |
|---|---|---|
| `db` | PostgreSQL 17 with pgvector | internal |
| `migrate` | Runs `alembic upgrade head` once, then exits | internal |
| `web` | API and built dashboard on `127.0.0.1:8000` | internal and edge |
| `worker-net` | Holds the worker's network and outbound firewall | internal and egress |
| `worker` | Runs syncs and cleanup (see [indexing](indexing.md)) | shares `worker-net` |
| `ollama` | Model server, no published port | internal |
| `embedder` | Creates passage vectors (see [search](search.md)) | internal |
| `ollama-pull` | One-off model download (`make model`) | egress |

`/healthz` reports the process is alive. `/readyz` reports database and schema readiness
(these decide `ready` or `not_ready`) and also names the model state in `checks.model`
(`ok`, `disabled`, or why it is unusable). A model problem never makes the service not ready:
searches fall back to keywords.

`GET /metrics` (Prometheus text) exists only when `METRICS_TOKEN` is set and needs
`Authorization: Bearer <token>`. It carries request latency and error counts by route template,
sync age, retries, queue ages and fallback volume. Neither metrics nor logs contain queries,
site keys, hostnames or tokens. See the [operator runbook](runbook-operator.md) for alert starting points.

Backups: `make backup`, and `make restore-check DUMP=...` to prove one in a fresh stack.
The local release gates and results are in [release-checklist.md](release-checklist.md).
How the dashboard shows progress is in [dashboard.md](dashboard.md).

The internal network has no route out. The worker reaches the internet only through the
firewalled `worker-net`. The model is downloaded by `make model`.

After recreating `worker-net`, recreate `worker` too (`make up` does this).

## Pausing indexing

Set `CRAWL_ENABLED=false` (all syncs) or `SCHEDULING_ENABLED=false` (daily syncs only) in
`.env`, then `make up`. Existing results are unaffected.

## Stopping invitations

Set `INVITES_ENABLED=false` in `.env`, then `make up`. Creating and redeeming invitations
answers 503; sign-in and revocation keep working.

## Recovering a bad start

Restore the last known-good Compose file and code (`git checkout <commit>`), then retry
against disposable data with `make clean-stack`. Never run that against data you need.

## Production notes (Phase 5, not yet tested)

- Set `APP_ENV=production` and an `https://` `PUBLIC_ORIGIN`.
- Behind a TLS proxy, set `FORWARDED_ALLOW_IPS` on `web` to the proxy's address. Without it
  every client shares the proxy's address for rate limiting.
