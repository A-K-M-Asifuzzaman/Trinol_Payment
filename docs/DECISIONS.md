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
- Receivers store Fernet ciphertext and a keyed phone fingerprint; responses expose
  last4 only. No activation without the upcoming paired-device health flow.
- Order environment derives from its immutable application. Composite foreign keys
  prevent attaching an order to an application in a different organization.
- Order idempotency uses PostgreSQL INSERT ON CONFLICT and a canonical request hash.
  Caller-supplied payment references are case-normalized and never assumed unique.
- State transitions into payment confirmation are not exposed by this increment.
  The future consume service must create the canonical payment/ledger/outbox in the
  same transaction before applying CONFIRMED.
