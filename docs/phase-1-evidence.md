# Phase 1 exit evidence (2026-11-30, local)

Exit criterion: an invited user completes sign-in and workspace isolation checks pass. **Met locally.**

## Decisions confirmed before implementation

| Topic | Decision |
|---|---|
| Editor scope | Every site in the workspace; no per-site assignment |
| Sign-in | Email and password; invitation links copied and sent by hand |
| Recovery | Operator CLI issues a one-time reset link after verifying the person |

## Commands and results

| Check | Result |
|---|---|
| `make test`: Ruff, pytest | 100 passed against a disposable PostgreSQL |
| `make test`: stale types, ESLint, typecheck, Vitest, build | passed; 7 frontend tests |
| Start from empty volumes (`make clean-stack`) | migrations ran `0001_baseline`, then `0002_identity`; services healthy |
| Restart of db, web, worker, Ollama (1A) | healthy again; `/readyz` ready |
| Ollama stopped (1A) | `/readyz` stayed ready |
| `/api/x`, `/.well-known/search` | JSON 404, not the dashboard |
| Network (1A) | web reaches Ollama; Ollama publishes no port; worker could not resolve an outside host |

## Required 1B checks (automated)

Two independent workspaces; cross-workspace reads and writes on every workspace route; foreign
IDs inside one's own workspace; expired, revoked, superseded and used invitations; six
simultaneous redemptions; logout; last-owner protection including two owners acting at once;
CSRF, origin and rate limits; password reset. See `backend/tests/`.

## Browser walkthrough (headless-controlled Chrome, test accounts, since deleted)

Operator sign-in and provisioning; owner invitation; last-owner refusal; editor invitation;
editor blocked from Members; password reset; expired-session notice; existing account joining a
second workspace; member removal taking effect; sign-out. At phone width the page did not
scroll sideways (tables scroll inside their own area; the narrowest window tested was 500 px).

## Outstanding

- Not tested: production mode behind TLS (only cookie flags are unit-tested).
- Not tested: restoring a known-good Compose file after a failed start (documented only).
- Operator screens list workspaces and owner invitations; audit events are read with SQL.
- The Compose internal network blocks outbound traffic. Phase 2 (crawler) and Phase 3
  (model download) need deliberate egress.
- Test warning: Starlette deprecates `httpx` in its test client.
- Dashboard screens have no component tests; coverage is the API client, helpers and the walkthrough.
