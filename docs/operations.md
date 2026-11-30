# Operations

## Services

| Service | Role | Network |
|---|---|---|
| `db` | PostgreSQL 17 with pgvector | internal |
| `migrate` | Runs `alembic upgrade head` once, then exits | internal |
| `web` | API and built dashboard on `127.0.0.1:8000` | internal and edge |
| `worker` | Idle until Phase 2 (`CRAWL_ENABLED` is fixed to false) | internal |
| `ollama` | Model server, no published port | internal |

`/healthz` reports the process is alive. `/readyz` reports database and schema readiness
and deliberately ignores Ollama.

The internal network has no route out. Later phases must handle that: the Phase 2 worker
needs restricted outbound access, and the Phase 3 model download needs a bootstrap step.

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
