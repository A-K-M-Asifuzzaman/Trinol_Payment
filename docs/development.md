# Local development

Requirements: Python 3.12+, uv, Node 22+, npm, PostgreSQL 16 (or Docker).

```sh
cp .env.example .env
docker compose -f infrastructure/compose.yaml up -d db
uv sync --frozen
uv run alembic upgrade head
npm ci
uv run uvicorn payflux.main:app --reload --no-access-log
# separate terminal
npm run dev:web
```

API: http://localhost:8000/docs, /health, /ready.
Web tooling probe: http://localhost:3000/api/health. Product UI starts in phase 5.
Docker development credentials are intentionally local-only; do not deploy them.

```sh
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
npm run lint
npm run typecheck
npm run build
```
