# Implementation plan

Read together with MASTER_PROMPT.md. No phase is complete until its checks pass.

| Phase | Deliverable | Status |
|---|---|---|
| 0 | Monorepo, API/web tooling, PostgreSQL, Docker, CI | Validated locally; Docker image pending daemon access |
| 1 | Database, users, organizations, RBAC, applications | Validated, including HTTP tenant isolation |
| 2 | Authentication, rotating sessions, invitations | Core implemented; recovery/email delivery pending |
| 3 | Personal receivers, provider capabilities, phone normalization | Pending |
| 4 | Orders, idempotency, state transitions | Pending |
| 5 | Hosted checkout, sender collection, SSE | Pending |
| 6 | Device pairing, identity, heartbeat | Pending |
| 7 | Android Keystore, Room, WorkManager, safe parsers | Pending |
| 8 | Signed ingestion, replay protection, deduplication | Pending |
| 9A | Reference-aware normalization and lookup | Pending |
| 9B | Shared verify/reserve/confirm consumption service | Pending |
| 9C | PostgreSQL reservation and consumption race tests | Pending |
| 9 | Deterministic matching, manual review, unmatched | Pending |
| 10 | Canonical payments, immutable ledger, concurrency | Pending |
| 11 | Transactional outbox and worker | Pending |
| 12 | Signed webhooks, retry, rotation, debugger | Pending |
| 13 | Dashboard, reconciliation, devices | Pending |
| 14 | Scoped API keys, test/live simulator, API logs | Pending |
| 15 | SDK, merchant examples, documentation | Pending |
| 15A/B | P1 WordPress/WooCommerce, Laravel/PHP integrations | Pending |
| 16 | Analytics and exports | Pending |
| 17 | Security, privacy, load hardening | Pending |
| 18 | Deployment and go-live verification | Pending |

## Initial inspection

The supplied folder contained only the 15 Markdown guides. The specified GitHub
remote was empty. Initialized main without overwriting any existing source.

## Validation strategy

Run Ruff formatting/lint, strict mypy, pytest against PostgreSQL 16, and Next.js
lint/typecheck/production build. Migration upgrade/downgrade tests and tenant
boundary tests precede payment code. Concurrency tests must use PostgreSQL, never
SQLite or in-memory locks. Android checks begin when its implementation begins.

## Product boundary

Only authorized, device-observed personal-MFS confirmations. No official provider
verification claims, OTP/PIN collection, app scraping, or raw-message webhooks.
Full P0 is not yet implemented; no payment processing is available in Phase 0.

## Validation recorded

- Python: Ruff, strict mypy, 4 tests passed including PostgreSQL tenant checks.
- Web: ESLint, TypeScript and Next.js production build passed.
- Docker Compose configuration validated. Image execution has not been tested.
- Auth core: registration/login, hashed refresh rotation/reuse, expiry, logout-all,
  invitations, RBAC and tenant HTTP checks passed. Email recovery is documented in
  authentication.md and remains unavailable until delivery is configured.
