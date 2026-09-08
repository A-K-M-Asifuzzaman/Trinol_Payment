# Decisions

- Use the requested FastAPI/SQLAlchemy/PostgreSQL modular monolith and Next.js 16.
- Lock Python dependencies with uv and JavaScript dependencies with npm.
- Create modules when their phase starts; reserved monorepo directories do not
  imply implemented SDKs, Android functionality, or merchant integrations.
- Database changes use Alembic. Tests use a separate PostgreSQL database.
- Generate request IDs internally and do not echo invalid request bodies or log
  exception parameters. Disable Uvicorn access logs to avoid query-string leaks.
- Frontend Phase 0 exposes a health route only. Checkout and dashboard visual
  implementation belongs to phases 5/13; no fake balances or payment controls.
- API sessions and payment transactions will be organization-scoped; application
  environment is part of data ownership from the first schema onward.
