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

Set both generated keys from `.env.example` in your untracked `.env` before using
authentication or receiver endpoints. No secrets are provided in the repository.
For Compose, run from the repository root so its variable interpolation reads `.env`.
Run migrations explicitly before starting the API container:

```sh
docker compose -f infrastructure/compose.yaml run --rm api .venv/bin/alembic upgrade head
docker compose -f infrastructure/compose.yaml up -d api
```

For database tests, create a separate database whose name ends in `_test`, migrate
it using PAYFLUX_DATABASE_URL, then set PAYFLUX_TEST_DATABASE_URL to the same URL.
Tests skip database cases when that variable is absent; CI always sets it.

```sh
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
npm run lint
npm run typecheck
npm run build
```
