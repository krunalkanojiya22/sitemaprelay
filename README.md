# SitemapRelay

Makes a website searchable for people and AI agents from its sitemap. The build order is in
[plans/V1-DEVELOPMENT-PLAN.md](plans/V1-DEVELOPMENT-PLAN.md).

**Status: Phase 5A (local release candidate) passes** ([checklist](docs/release-checklist.md)).
Accounts, DNS verification, indexing, search, a Markdown API for agents, install snippets,
metrics, backup and restore work locally. The production rollout (5B) has not started and needs
the owner's explicit permission.

## Requirements

Docker with Compose, [uv](https://docs.astral.sh/uv/), Node 24 and make.

## Run it

```sh
make up                                   # creates .env, builds, migrates, starts
make model                                # once: download the embedding model
make operator EMAIL=you@example.com       # prompts for a password
```

Open <http://localhost:8000> (use `localhost`, not `127.0.0.1`: the origin is checked).
Sign in, open **Operator**, create a workspace and send the owner the one-time link.

| Command | Does |
|---|---|
| `make up` / `make down` | Start or stop the stack, keeping data |
| `make test` | Backend and frontend checks against a disposable database |
| `make logs` | Follow service logs |
| `make clean-stack` | **Deletes local data and model volumes**, then starts fresh |
| `make reset-password EMAIL=… VERIFIED_BY="…"` | Issue a one-time reset link |

## Layout

| Path | Contents |
|---|---|
| `contracts/` | Authoritative OpenAPI contract and fixtures |
| `backend/` | FastAPI app, worker, CLI, Alembic migrations, tests |
| `frontend/` | React dashboard (Vite, Tailwind, shadcn/ui) |
| `docker/` | Worker network firewall |
| `docs/` | Access rules, contract policy, [indexing](docs/indexing.md), [search](docs/search.md), [installation](docs/installation.md), [operations](docs/operations.md), [dashboard](docs/dashboard.md), [operator](docs/runbook-operator.md) and [customer](docs/runbook-customer.md) runbooks, [release checklist](docs/release-checklist.md), phase evidence |
| `scripts/` | Test agent and latency measurement |
| `eval/` | Judged search queries |

For frontend development, run the stack, add `EXTRA_ALLOWED_ORIGINS=http://localhost:5173`
to `.env`, run `make up`, then `npm run dev` in `frontend/`.
