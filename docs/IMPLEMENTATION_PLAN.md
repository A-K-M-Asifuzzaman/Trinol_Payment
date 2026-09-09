# Implementation plan

Read together with MASTER_PROMPT.md. No phase is complete until its checks pass.

| Phase | Deliverable | Status |
|---|---|---|
| 0 | Monorepo, API/web tooling, PostgreSQL, Docker, CI | Validated locally and in GitHub CI, including Docker build |
| 1 | Database, users, organizations, RBAC, applications | Validated, including HTTP tenant isolation |
| 2 | Authentication, rotating sessions, invitations | Implemented; recovery, verification and encrypted SMTP jobs validated |
| 3 | Personal receivers, provider capabilities, phone normalization | Validated |
| 4 | Orders, idempotency, state transitions | Validated; checkout assignment follows in phase 5/6 |
| 5 | Hosted checkout, sender collection, SSE | Implemented and validated for test checkout; live gated |
| 6 | Device pairing, identity, heartbeat | Implemented and validated through signed simulator |
| 7 | Android Keystore, Room, WorkManager, safe parsers | Validated: APK build, lint, 3 unit tests, Keystore/Room emulator test |
| 8 | Signed ingestion, replay protection, deduplication | Validated with PostgreSQL concurrency and Android round-trip |
| 9A | Reference-aware normalization and lookup | Validated with tenant and collision tests |
| 9B | Shared verify/reserve/confirm consumption service | Validated; API-key scoped and atomically persisted |
| 9C | PostgreSQL reservation and consumption race tests | Validated with independent database connections |
| 9D | Deterministic matching, manual review, unmatched | Validated |
| 9E | Reconciliation operator UI | Validated with secure server-side session proxy |
| 10 | Canonical payments, immutable ledger, concurrency | Validated |
| 11 | Transactional outbox and worker | Validated |
| 12 | Signed webhooks, retry, rotation, debugger | Validated |
| 13 | Dashboard, reconciliation, devices | Validated |
| 14 | Scoped API keys, test/live simulator, API logs | Validated |
| 15 | SDK, merchant examples, documentation | Validated |
| 15A/B | P1 WordPress/WooCommerce, Laravel/PHP integrations | Validated in GitHub CI |
| 16 | Analytics and exports | Validated |
| 17 | Security, privacy, load hardening | Validated; capacity run awaits deployment environment |
| 18 | Deployment and go-live verification | Release candidate ready; cloud apply and live approvals remain |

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

- Python: Ruff, strict mypy, 72 tests passed including PostgreSQL tenant checks.
- Web: ESLint, TypeScript and Next.js production build passed.
- Docker Compose configuration validated. Local Docker daemon is stopped; Docker
  image build passed in GitHub Actions run 34191569393 on commit 7be442c.
- Auth core: registration/login, hashed refresh rotation/reuse, expiry, logout-all,
  invitations, RBAC and tenant HTTP checks passed. Recovery codes, verification and
  encrypted email jobs are implemented; SMTP deployment settings remain external.
- Receiver encryption, normalized deduplication, masked output, test/live filters,
  strict integer money, metadata bounds, cancellation and terminal states checked.
- Separate PostgreSQL connections: three simultaneous identical creates return
  one order and one audit entry; simultaneous refresh rotates once then revokes the
  family on reuse. Baseline suite passed with no skipped database tests.
- Checkout/device additions: 35 total tests cover replay, body mutation, timestamp
  windows, revocation, expired pairing/session, disabled receiver, tenant/session
  scope, sender lock, test/live routing, soft limit, expiry and private-data-free SSE.
- Browser: native desktop and 390px mobile layouts, provider choice, invalid sender,
  valid sender/receiver assignment and waiting state checked against the real local
  API. See design/REVIEW.md for concept comparison and screenshot evidence.

## Current boundary / next work

This is a working account, receiver, order and explicit payment-confirmation API.
Receivers begin PENDING_DEVICE and become routable only with a recent ready signed
heartbeat. Test checkout fixes sender/receiver and moves orders to AWAITING_PAYMENT.
Live checkout remains gated until authorized provider parsing is validated on a
physical device.
Verification reservations, single-use confirmation, canonical payment records,
ledger entries, normalized outbox rows, signed webhook delivery and scoped API keys
and the operations dashboard are implemented. Android test
pairing, parsers and encrypted offline queue, plus signed ingestion and canonical
deduplication, deterministic matching and safe outbox claiming are validated. Next
is deployment and go-live verification. Production credentials remain deployment
inputs.

- Recovery increment: reset/verification purpose binding, expiry, replay, password
  whitespace, session revocation, encrypted queue, retry and payload erasure checked.

- Android: JDK 17 / SDK 35 APK build and lint passed; three JVM tests and one
  Android 15 emulator test validate protocol bytes, parsers, origins, Keystore
  signatures, encrypted persistence across reopen and queue deduplication.
- Ingestion: signed Android-to-API round-trip, raw-body mutation/replay, per-device
  idempotency, two-device concurrency, provider/source deduplication, conflicting
  evidence, weak-fingerprint ambiguity, live gating, tenant isolation and masked
  API output validated. Four ingestion tests bring the backend total to 42.
- Reference lookup: canonical/provider IDs and normalized references are scoped by
  organization and application environment. Optional provider, receiver and sender
  evidence resolves collisions; unresolved collisions return TRANSACTION_AMBIGUOUS.
- Verification: application API keys are hashed, scoped and revocable. Verify uses
  PostgreSQL locks and expiring tokens; confirm persists payment, match, ledger,
  audit, usage and privacy-safe outbox data atomically. Two focused integration
  tests establish error handling and privacy behavior.
- Concurrency: simultaneous verification and confirmation calls use independent
  PostgreSQL sessions. Exactly one reservation and one canonical payment win; the
  other calls receive deterministic conflict errors.
- Matching: exact evidence auto-confirms through the shared consume service.
  Contradictory, ambiguous, late and unmatched evidence remains visible in a
  reconciliation case. Manual match, annotation, unrelated resolution, reversal,
  tenant denial and internal-vs-public consumption races are covered. Backend total:
  52 tests, including tenant-scoped organization discovery.
- Reconciliation UI: operator credentials are exchanged server-side for HttpOnly
  access and refresh cookies. The responsive queue supports organization and state
  filters, case evidence, candidate selection, manual matching, notes, unrelated
  resolution and reversal without exposing bearer tokens to browser JavaScript.
- Payments and ledger: tenant/application-scoped payment list and detail APIs expose
  canonical payment data, match reasons and the ordered ledger timeline. PostgreSQL
  rejects ledger updates, deletes and truncation. Existing independent-connection
  races prove one payment per transaction and one current payment per order.
- Outbox worker: due events use lock-skipping leases, unique claim fencing, bounded
  exponential retry and a dead-letter state. Bounded maintenance batches persist
  order expiry and device offline/recovery events atomically. The Compose worker
  runs maintenance and signed webhook delivery from the same durable queue.
- Webhooks: public HTTPS endpoints receive deterministic privacy-minimized bodies
  signed over exact bytes. Per-attempt IDs, fixed retry intervals, dead letters,
  endpoint/application isolation, encrypted one-time secrets, rotation, disable,
  delivery history and targeted redelivery are validated. Payment state remains
  unchanged when delivery fails.
- Dashboard: the secure operator session exposes organization/environment-scoped
  totals, seven-day volume, provider distribution, recent masked transactions,
  device and webhook health, and the latest payment lifecycle. Desktop and 390px
  mobile production renders, dark mode, keyboard focus and empty states were checked.
- Developer API: test/live keys are shown once, stored as digests, scoped, expiring
  and revocable. Merchant order, payment, transaction and webhook routes inherit the
  key's organization, application and environment. Authenticated calls write only
  request ID, method, path and IP metadata; authorization headers, query strings and
  bodies are never retained.
- Simulator: all seven test scenarios enter the production normalization,
  deduplication, risk, matching, ledger and outbox path. Live applications are
  rejected before order lookup. Focused PostgreSQL checks cover success, wrong
  sender, underpayment, overpayment, duplicate, delayed and unmatched outcomes.
- SDK and examples: the zero-runtime-dependency `@payflux/sdk` covers orders,
  payments, transactions, webhooks, stable errors and constant-time webhook
  verification. Node, Python, webhook-receiver and Next.js examples keep keys on the
  server and fulfill only from verified events. SDK tests, example typechecks and
  both Next.js production builds pass.
- P1 integrations: the PHP 8.1 SDK provides hosted-order calls and exact-body
  webhook verification. The generic WordPress plugin adds server-side checkout and
  deduplicated webhook actions; WooCommerce fulfills only from the verified event;
  Laravel supplies the same client through its service container. Compatibility,
  configuration, test-mode and uninstall behavior are documented with PHP CI gates.
- Analytics: bounded environment-scoped windows report conversion, review,
  unmatched, confirmation-time, provider, receiver, webhook and current device
  health measures. The finance CSV is capped at 10,000 rows and contains no sender
  or secret material. PostgreSQL tests cover tenant and environment isolation.
- Hardening: production configuration rejects placeholder database credentials,
  malformed authentication/encryption keys, non-HTTPS public/CORS origins and SMTP
  without STARTTLS. Database-backed limits cover auth, checkout, devices, API keys
  and reconciliation actions. Encrypted observation payloads are erased in bounded
  retention batches without deleting canonical audit facts. Dependency, secret-scan
  and Android gates run in CI; the k6 plan covers 100 organizations, 1,000 active
  checkouts, ingestion bursts and optional delivery checks in a disposable target.
- Deployment: the published Render schema accepts the Singapore showcase API with
  combined workers, backed by Neon PostgreSQL; Vercel hosts the Next.js web app. Render
  database URLs normalize to the async driver, deploys wait for CI, migrations run
  before API rollout, and the local public-health verifier passes against the real
  API, database readiness check and production web server. Cloud secrets, paid plan
  selection, restore drill, capacity run and provider authorization remain operator
  go-live actions.
