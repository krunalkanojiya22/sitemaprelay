.PHONY: bootstrap up down logs test test-backend test-frontend test-db clean-stack operator reset-password

bootstrap:
	./scripts/bootstrap.sh
	cd backend && uv sync --frozen
	cd frontend && npm ci --no-audit --no-fund

up: bootstrap
	docker compose up -d --build --wait db web worker ollama

down:
	docker compose down

logs:
	docker compose logs -f --tail=100

test-db:
	docker compose --profile test up -d --wait test-db

test: test-backend test-frontend

test-backend: test-db
	cd backend && uv run ruff check . && uv run pytest -q

test-frontend:
	cd frontend && npm run types:check && npm run lint && npm run typecheck && npm test && npm run build

# DESTROYS local database and model volumes, then starts from empty.
clean-stack: bootstrap
	docker compose --profile test down -v --remove-orphans
	docker compose up -d --build --wait db web worker ollama

operator:
	@test -n "$(EMAIL)" || (echo "usage: make operator EMAIL=you@example.com"; exit 1)
	docker compose exec web python -m app.cli bootstrap-operator --email "$(EMAIL)"

reset-password:
	@test -n "$(EMAIL)" -a -n "$(VERIFIED_BY)" || (echo 'usage: make reset-password EMAIL=a@b.c VERIFIED_BY="how you verified"'; exit 1)
	docker compose exec web python -m app.cli reset-password --email "$(EMAIL)" --verified-by "$(VERIFIED_BY)"
