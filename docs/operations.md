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
and deliberately ignores Ollama.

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
