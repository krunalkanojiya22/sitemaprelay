# SitemapRelay

Makes a website searchable for people and AI agents from its sitemap. The build order is in
[plans/V1-DEVELOPMENT-PLAN.md](plans/V1-DEVELOPMENT-PLAN.md).

**Status: Phase 4 (agent installation).** Accounts, DNS verification, indexing, search, a
Markdown API for agents, install snippets and installation checks work. The release phase is
not done.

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
| `docs/` | Access rules, contract policy, [indexing](docs/indexing.md), [search](docs/search.md), [installation](docs/installation.md), operations, phase evidence |
| `scripts/` | Test agent and latency measurement |
| `eval/` | Judged search queries |

For frontend development, run the stack, add `EXTRA_ALLOWED_ORIGINS=http://localhost:5173`
to `.env`, run `make up`, then `npm run dev` in `frontend/`.
