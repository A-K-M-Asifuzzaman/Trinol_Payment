# Trinol Payment / PayFlux — Master Codex Specification

## Mission
Build a production-minded, low-cost, multi-tenant Bangladesh-focused payment-confirmation and reconciliation SaaS centered on PERSONAL MFS receiver accounts.

Supported P0 targets:
- Personal bKash
- Personal Nagad
- Personal Rocket
- Personal Upay

P0 MUST NOT require merchant accounts, official merchant API credentials, or payment-gateway credentials.

### P0 confirmation flow
Customer sends money → personal MFS account → authorized Android device observes a legitimate transaction confirmation → companion app locally extracts permitted structured transaction metadata → device signs the event → backend authenticates it and applies replay/deduplication controls → deterministic reconciliation engine matches it to a pending order → payment is confirmed → immutable ledger/outbox updated → signed webhook delivered → merchant application fulfills.

Never claim personal-account confirmation is direct official bKash/Nagad/Rocket/Upay server verification. Use: transaction detected, device-observed transaction, reconciled, matched, payment confirmed.

## Safety and privacy boundaries
Never intercept/store OTPs, PINs, passwords, contacts, entire SMS inboxes, unrelated messages, or private app databases. Never abuse AccessibilityService or bypass Android/provider security. Only process transaction-confirmation information where permission/policy permits. If real access is unavailable, implement a safe adapter + simulator and continue.

## Stack
Backend: Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, PostgreSQL, asyncpg, httpx, structlog, Argon2id, JWT, cryptography, pytest, ruff, mypy where practical, Hypothesis where useful.

Web: Next.js 16+, TypeScript, App Router, Tailwind, shadcn/ui, Lucide, React Hook Form, Zod, TanStack Query, Recharts, next-themes.

Android: Kotlin, Jetpack Compose, Coroutines, Room, WorkManager, Retrofit/Ktor, Android Keystore, QR pairing.

Infra: Vercel frontend; Railway/Render/Fly/small VPS backend; Neon/Supabase/standard PostgreSQL. Target near-$0 development and roughly $5–20/month early production where realistic.

Architecture: modular monolith. No Kafka, Kubernetes, RabbitMQ, Elasticsearch, service mesh, Docker Swarm, or mandatory Redis for P0. Use PostgreSQL-backed outbox/jobs and locking.

## Monorepo
```
apps/api
apps/web
apps/android
packages/sdk-js
packages/shared-types
examples/nextjs
examples/node
examples/python
examples/webhook-receiver
docs
scripts
infrastructure
.github/workflows
```

## Core tenancy
Primary tenant: Organization. It owns applications, members, personal MFS receiver accounts, devices, orders, transactions, payments, API keys, webhooks, audit logs and analytics. Every owned query must be organization-scoped. Never trust organization_id directly from frontend. Add cross-tenant security tests.

Roles: owner, admin, developer, finance, support, viewer. Central capability authorization such as organization.manage, members.manage, payments.read, orders.write, transactions.review, devices.manage, api_keys.manage, webhooks.manage, audit.read, analytics.read.

## Applications
An organization may have multiple apps (ERP, POS, ecommerce, SaaS, mobile app), each with API keys, webhooks, branding, test/live separation, orders and analytics.

## Personal receiver accounts
ReceiverAccount fields: id, organization_id, provider, label, encrypted/canonical phone, masked last4, account_type=PERSONAL for P0, confirmation_method=DEVICE_EVENT, status, priority, optional soft daily limit, metadata, timestamps. Providers: BKASH/NAGAD/ROCKET/UPAY.

Normalize Bangladesh phones to 8801XXXXXXXXX. Never use float for money; store integer minor units (paisa).

## Device security
Device fields: organization, device_uuid, installation_id, public key, platform/model/version/app version, status, trust/health, last seen/event/IP, paired/revoked timestamps.

Pairing: short-lived QR/manual pairing session (5–10 min). Android generates asymmetric keypair in Keystore; private key never leaves device. Device submits public key and challenge proof.

Critical device requests include device_id, timestamp, nonce, body hash and signature. Backend verifies public key, timestamp window, nonce uniqueness, device state and body. Heartbeat estimates clock drift and reports queue/app/parser/background state.

## Transaction source architecture
Use TransactionSourceAdapter with DeviceMessageSourceAdapter, ManualTransactionSourceAdapter and SimulatorSourceAdapter. Future adapters: official provider APIs, bank, CSV. Matching must not depend directly on Android.

Canonical IncomingTransaction: organization, receiver account, provider, normalized sender, amount_minor, currency, provider transaction ID when present, occurred/received times, source/device/event/hash, parser version/confidence, safe metadata/status.

## Android processing
Versioned PaymentMessageParser interface + ProviderParserRegistry. Provider-specific logic isolated. Sanitized fixtures and parser regression tests. Do not collect unrelated/OTP data. Room offline queue with retry states; WorkManager handles safe retries. No endless background loops.

## Deduplication
Use strongest identifiers: provider+transaction_id when present, source_event_id, source_hash, and safe fallback fingerprint windows. Same transaction observed by two devices must produce one canonical transaction and never double-credit.

## Orders and checkout
Order fields: public/internal IDs, organization/application, reference, idempotency key, description, amount_minor, BDT, preferred provider, assigned receiver, customer details, explicit state, expiry, metadata, timestamps.

States: CREATED, AWAITING_PAYMENT, CANDIDATE_FOUND, VERIFYING, CONFIRMED, MANUAL_REVIEW, EXPIRED, CANCELLED, FAILED. Enforce valid transitions.

Idempotency-Key: same key+same payload returns existing; same key+different payload => 409.

Hosted checkout `/pay/[publicOrderId]`: mobile-first merchant identity, amount, expiry, provider choice, receiver, sender entry, instructions, status. SSE preferred; polling fallback. Never trust success redirects.

ReceiverRoutingService selects among multiple personal receiver numbers using provider, enabled status, device health, priority, configured soft limits/recent volume.

## Matching engine
Deterministic and explainable. Decisions: AUTO_MATCH, MANUAL_REVIEW, NO_MATCH, DUPLICATE, REJECTED. Return score/reason codes/conflicts/candidate.

Strong auto-match requires same tenant, receiver, provider, exact amount, expected sender, eligible pending order, unused transaction and reasonable time window. Never use naive amount-only auto-matching when ambiguous.

Wrong amount, different sender, identical candidate orders, late payment, uncertain transaction => manual review/unmatched as appropriate. Never silently discard legitimate transaction events.

## Reconciliation
First-class views: Matched, Unmatched, Needs Review, Duplicates, Late Payments, Resolved. Authorized users can match, mark unrelated, create order from transaction, annotate, or reverse an incorrect manual association. All changes audited; never delete history.

## Payments and immutable ledger
Canonical Payment separate from Order. Append-oriented LedgerEntry types include TRANSACTION_DETECTED, MATCH_CANDIDATE_FOUND, PAYMENT_CONFIRMED, TRANSACTION_UNMATCHED, MANUAL_MATCH, MATCH_REVERSED, ORDER_EXPIRED, DUPLICATE_DETECTED.

Atomic confirmation transaction: lock transaction/order; ensure transaction unused and order eligible; create payment/match/ledger; update order; create outbox; commit. Use constraints + SELECT FOR UPDATE where appropriate.

Critical invariants: one provider transaction cannot confirm multiple orders; one order cannot be confirmed twice; no cross-tenant matching; duplicate device submissions harmless; webhook retry never duplicates payment state; confirmed order has canonical payment association.

## Transactional outbox and jobs
PostgreSQL outbox fields: id, event_type, aggregate_type/id, payload, status, attempts, available_at, timestamps. Worker handles webhooks, order expiry, retries and device-offline checks using safe DB claiming such as FOR UPDATE SKIP LOCKED. Webhook failure must never roll back confirmed payment.

## Webhooks
Events: order.created, order.awaiting_payment, transaction.detected, payment.confirmed, payment.manual_review, transaction.unmatched, order.expired, device.offline/recovered.

HMAC-SHA256 headers: PayFlux-Event, PayFlux-Delivery-ID, PayFlux-Timestamp, PayFlux-Signature. Sign timestamp + '.' + raw body. Support secret rotation, event_id stable across retries, unique delivery_id per attempt, retries immediate/30s/2m/10m/30m/2h/8h/24h, debugger and manual redelivery. Merchant docs must verify signature/timestamp and process event idempotently.

## API keys and environments
Keys: pf_test_... and pf_live_..., secret shown once and stored hashed. Scopes: orders.read/write, payments.read, transactions.read, webhooks.manage. Track creator/last use/IP/revocation/expiry. Test/live data isolation is mandatory.

## Simulator
First-class developer simulator supports success, wrong sender, underpay, overpay, duplicate, delayed and unmatched. Simulator enters the same normalized ingestion→dedup→risk→matching→ledger→outbox→webhook pipeline. Never expose test simulator in live mode.

## API
Version `/api/v1`. Minimum: orders create/list/get/cancel; payments list/get; transactions list/get; webhooks create/list; API keys create/revoke; device pair/events/heartbeat.

Stable error envelope with code/message/request_id/details. Codes include AUTH_INVALID, FORBIDDEN, API_KEY_INVALID, ORDER_NOT_FOUND, ORDER_ALREADY_CONFIRMED, ORDER_EXPIRED, INVALID_PROVIDER, INVALID_AMOUNT, DEVICE_REVOKED, DEVICE_SIGNATURE_INVALID, REPLAY_DETECTED, TRANSACTION_DUPLICATE, TRANSACTION_AMBIGUOUS, RATE_LIMITED, IDEMPOTENCY_CONFLICT.

## Authentication
Registration/login/logout/refresh rotation, password reset/email verification architecture, Argon2id, hashed refresh tokens, reuse detection, session management/logout-all. Invitations are single-use/expiring/hashed.

## Audit and risk
Audit login/device/receiver/API key/order/transaction/payment/manual match/reversal/webhook/role events with actor, organization, resource, IP/user-agent, safe metadata and UTC time.

Rule-based risk/anomaly signals only: duplicate IDs/hash, sender/receiver mismatch, timestamp/nonce/signature issues, parser uncertainty, multiple candidates, same event from multiple devices. Status NORMAL/REVIEW/BLOCKED. Use neutral wording, not unsupported fraud accusations.

## Dashboard
Modern, minimal, professional fintech/developer UI, responsive light/dark. Sidebar: Overview, Orders, Payments, Transactions, Reconciliation, Payment Links, Receiver Accounts, Devices, Analytics, Developers (API Keys/Webhooks/API Logs/Simulator/Docs), Team, Settings.

Overview: confirmed amount, confirmed payments, pending, review, charts, provider split, recent transactions, device/webhook health, unmatched amount. Detailed payment timeline: order created→checkout→sender→transaction detected→candidate→confirmed→webhook created/delivered.

## Android UI
Welcome, Pair Device, QR Scanner, Pair Confirmation, Home, Recent Transactions, Upload Queue, Provider Status, Diagnostics, Privacy, Settings. Diagnostics: API/pairing/clock drift/background/battery/heartbeat/upload/queue/parser versions. Privacy clearly says no OTP/PIN/password/contact/unrelated-message collection.

## Analytics/export
Confirmed amount/count, confirmation/manual-review rates, unmatched value, avg confirmation time, provider/receiver distribution, webhook success, device uptime. CSV export for finance.

## SDK/examples
Create JS SDK `@payflux/sdk`, Python usage example, complete Next.js merchant example and secure webhook examples. Merchant fulfillment only after signed webhook or server-side PayFlux query, never browser redirect.

## Provider adapter migration
ProviderAdapter capability model: supports_device_confirmation, supports_official_api, supports_refund/query/qr/dynamic checkout. P0 uses device-observed personal account confirmation. Future official APIs must be swappable without changing merchant-facing order API. Never fabricate official credentials.

## Database
At minimum: users, user_sessions, organizations, organization_members/invitations, applications, receiver_accounts, devices, device_pairings/nonces, orders, checkout_sessions, transaction_events, payments, payment_matches, ledger_entries, manual_reviews, risk_events, api_keys, webhook_endpoints/deliveries, outbox_events, audit_logs. Use Alembic, UTC timestamps, appropriate indexes and unique constraints.

## Security/operations
Structured logs with secret/phone redaction; request IDs; /health and /ready; CORS allowlist; HSTS/CSP/X-Content-Type-Options/Referrer-Policy/frame protections where appropriate; rate limiting for auth/checkout/device/API/manual actions; no committed secrets; `.env.example`; backup/deployment docs.

## Tests
Auth/session/tenancy, phone normalization, receiver creation, device pairing/expiry/revocation/signatures/replay/clock, exact and ambiguous matching, wrong sender/amount, duplicates, two-device concurrency, late/expired/unmatched/manual/reversal, order idempotency, webhook signatures/retries/rotation/idempotency, API key scopes, IDOR/malformed/oversized/SQL injection-like inputs. Hypothesis where useful. k6/Locust plan for 100 orgs, 1,000 checkouts, ingestion bursts/webhooks.

## Documentation
Create architecture, data model, personal MFS model, Android bridge/device security/provider parsers/transaction ingestion/matching/payment ledger/reconciliation/webhooks/API auth/idempotency/security/privacy/deployment/provider compliance/go-live/disaster recovery docs, plus `docs/IMPLEMENTATION_PLAN.md` and `docs/DECISIONS.md`.

## Phases
0 repo/tooling/Docker/CI
1 database/users/org/RBAC/apps
2 auth/sessions
3 personal MFS receivers/provider abstraction/phone normalization
4 orders/idempotency/state machine
5 hosted checkout/SSE
6 device pairing/identity/heartbeat
7 Android/Keystore/Room/WorkManager/parsers
8 signed ingestion/replay/dedup
9 matching/manual review/unmatched
10 payments/ledger/concurrency
11 outbox/worker
12 webhooks/retries/debugger
13 dashboard/reconciliation/devices
14 API keys/test-live/simulator/logs
15 SDK/examples/docs
16 analytics/exports
17 security/load/privacy hardening
18 deployment

For every phase: inspect → implement → format/lint/typecheck/test → fix → update plan/decisions → inspect diff → commit → push → continue. Do not claim DONE without validation.

## P0 definition of done
Register → organization/app → personal receiver → Android test device paired/online → create ৳500 order → checkout/sender → development Android/simulator creates legitimate structured signed event → signature/replay checks → canonical transaction → exact match → payment + ledger → order CONFIRMED → outbox → live checkout/dashboard update → signed webhook → example merchant verifies/fulfills → duplicate and second-device copy harmless → cross-tenant access impossible.

## Final directive
BUILD the working system, not just docs/scaffolding/UI. Do not leave P0 core as TODO or fake data. If blocked by real external credentials/permissions/provider policy, implement the safe adapter/simulator, document the limitation, and continue everything else.

# V2 ADVANCED TRANSACTION VERIFICATION & COMPETITIVE UPGRADE

## Reference-aware transaction identity
Treat a provider payment reference (for example an allowed customer-supplied reference embedded in a payment flow) as a first-class matching signal when the provider/channel exposes it. Add `payment_reference` / `provider_reference` to normalized transaction and order/checkout models. Never assume every provider/account/message supports references.

Preferred matching evidence, strongest first where available:
1. canonical provider transaction ID uniqueness
2. organization + receiver account ownership
3. provider reference/payment reference exact match
4. exact amount
5. normalized sender match
6. eligible order state
7. time proximity
8. device/source confidence

Reference-aware matching must improve confidence but must never override tenant boundaries, duplicate-use protection, or contradictory evidence.

## Verify -> Reserve -> Confirm / Consume protocol
Add an explicit backend transaction-consumption protocol for merchant integrations and internal automatic matching.

State machine for canonical transaction usability:
`AVAILABLE -> RESERVED -> CONSUMED`

Additional exceptional states may include `REVIEW`, `REJECTED`, `EXPIRED_RESERVATION` as implementation metadata, but consumption history must be auditable.

### VERIFY / RESERVE
Expose a server-side API such as:
`POST /api/v1/transactions/verify`

Accept one strong lookup selector:
- transaction_id, OR
- provider_reference/payment_reference where supported

and expected amount. Also scope by authenticated application/organization and optionally provider/receiver.

The operation MUST:
- authenticate server-side API key
- enforce tenant/application scope
- locate canonical transaction
- validate amount
- ensure transaction is not consumed
- detect existing active reservation
- atomically create a short-lived reservation
- return a reservation token/id
- return only appropriately masked sender/receiver data at verify stage
- return provider, amount, reference, timestamp, transaction status and safe match evidence
- never return raw SMS by default

Use a short reservation TTL, configurable and documented. A starting default may be 60 seconds, but make it configuration-driven.

### CONFIRM / CONSUME
Expose:
`POST /api/v1/transactions/confirm`

Require:
- transaction identity
- expected amount
- reservation_id/token

The operation MUST atomically verify that:
- reservation exists
- reservation belongs to same application/tenant
- reservation is unexpired
- transaction is still AVAILABLE/RESERVED to that reservation
- amount and transaction identity match

Then:
- mark transaction CONSUMED exactly once
- associate canonical Payment/Order where applicable
- write ledger entries
- write audit event
- write transactional outbox event
- invalidate reservation
- return confirmed transaction/payment data according to permissions

A consumed transaction can never be reused to confirm another order.

### Reservation expiry
If a reservation expires before confirmation:
- transaction becomes available again only if it was never consumed
- expiry is recorded
- no payment/order state is changed merely because reservation expired

### Concurrency invariant
Two concurrent verification attempts for the same AVAILABLE transaction must not both receive independently consumable reservations. Enforce this with database locking/unique constraints, not application memory.

## Automatic matcher integration
The internal automatic reconciliation engine should use the SAME reservation/consumption primitives or equivalent shared transaction-domain service, not a completely separate unsafe path. There must be one authoritative rule for transaction consumption.

## Masked verification response
At pre-confirmation stage, return masked sensitive fields such as sender number according to role/API scope. Example concept:
`017****5678`

Do not reveal more data than needed for verification. Full sender data, where retention and permissions allow it, may be returned only after successful confirmation or to authorized finance/reconciliation roles.

## Transaction lookup API
Add APIs such as:
- `POST /api/v1/transactions/verify`
- `POST /api/v1/transactions/confirm`
- `GET /api/v1/transactions/{id}`
- `GET /api/v1/transactions/{id}/timeline`

Use stable errors:
- TRANSACTION_NOT_FOUND
- TRANSACTION_ALREADY_CONSUMED
- TRANSACTION_RESERVED
- RESERVATION_EXPIRED
- RESERVATION_MISMATCH
- AMOUNT_MISMATCH
- REFERENCE_MISMATCH
- FEATURE_DISABLED

## Reference collision handling
Payment references are not universally unique. Scope reference searches by organization/application/provider/receiver/time where appropriate. Never globally assume `ORDER-1001` is unique.

If multiple candidate transactions share the same reference:
- exact amount + sender + receiver + provider + time should resolve when deterministic
- otherwise route to manual review

## Reference generation
Hosted checkout may generate short customer-friendly references when a provider payment UX supports entering references. Requirements:
- non-sequential/public-safe
- collision resistant within application scope
- case-normalized
- human-readable where useful
- never encode sensitive data

## Transaction reservations table
Add a table similar to:
`transaction_reservations`

Fields:
- id
- organization_id
- application_id
- transaction_event_id/canonical_transaction_id
- reservation_token_hash
- status
- created_at
- expires_at
- confirmed_at
- cancelled_at
- request_id
- idempotency_key optional
- safe metadata

Statuses:
ACTIVE
CONFIRMED
EXPIRED
CANCELLED

Use unique constraints/partial indexes so one canonical transaction cannot have conflicting active consumable reservations.

## Usage / credit architecture (future-ready, not mandatory billing P0)
Do NOT force paid verification credits in P0. However, create usage metering abstractions so plans can later limit or bill for:
- successful verifications
- API calls
- receiver accounts
- devices
- webhook volume

Create append-only `usage_events` or equivalent P1 architecture. Do not deduct monetary/plan credits inside the core transaction atomicity unless subscription requirements later demand it.

## Raw message privacy rule
Raw payment SMS/message content must NOT be part of ordinary webhook payloads or normal merchant API responses.

Default normalized transaction payload:
- provider
- amount_minor
- currency
- masked sender or permitted sender field
- receiver identifier/mask
- provider transaction id
- payment/provider reference
- occurred_at
- detected_at
- payment/order IDs
- confirmation source
- safe evidence/reason codes

If raw source retention is ever enabled for debugging/compliance:
- opt-in / tightly scoped
- encrypted
- short retention
- privileged access
- audited access
- excluded from normal webhook payloads

## Stronger webhook contract
Webhook payloads must include:
- event_id
- event_type
- event_version
- api_version
- delivery_id in headers
- occurred_at
- organization/application-safe identifiers
- normalized payment/transaction object
- no secrets/raw auth data

Support signed webhook replay verification and endpoint secret rotation.

## Integration ecosystem roadmap
Add integration architecture and phased deliverables:

P1:
- WooCommerce plugin
- WordPress generic plugin
- PHP integration examples
- Laravel package

P2:
- WHMCS module
- Perfex CRM plugin
- Shopify app where platform rules permit
- additional ecommerce/ERP adapters

All integrations MUST call the same public Trinol Payment API. Do not duplicate payment logic inside plugins.

## Plugin security baseline
Every plugin/module must:
- keep API secret server-side
- never trust browser success redirect
- verify webhook signature or query server-side payment status
- use idempotent fulfillment
- store only required identifiers
- support test/live separation
- expose diagnostics without leaking secrets

## Hosted invoice abstraction
Add Invoice/Payment Link compatibility on top of Order rather than a separate inconsistent payment engine. An invoice can create or own an underlying Order/PaymentIntent-style entity.

P1 invoice fields may include customer name/email, description, amount, due date, metadata, success/cancel URLs, webhook/application relation.

## Redirect-domain security
For hosted checkout/invoice integrations, validate configured success/cancel callback origins against application allowlists. Never allow arbitrary attacker-controlled redirect URLs supplied ad hoc by untrusted clients.

## API metadata limits
Apply explicit JSON metadata size limits (for example a configurable 1-4 KB range). Reject oversized/deeply nested metadata. Document supported scalar/object types and serialization behavior.

## Verification feature flags
Allow application-level feature flags for advanced transaction verification APIs, manual confirmation and future integrations. Disabled features must return stable FEATURE_DISABLED errors, not partially execute.

## Advanced audit timeline
Transaction detail timeline should include:
DETECTED -> NORMALIZED -> DEDUP_CHECKED -> MATCH_CANDIDATES -> RESERVED -> VERIFIED/MASKED_RESPONSE -> CONFIRMED/CONSUMED -> PAYMENT_CONFIRMED -> OUTBOX_CREATED -> WEBHOOK_DELIVERED

Reservation expiry/cancellation/retry must appear in timeline.

## New critical tests
Add tests for:
- verify by transaction ID
- verify by provider/payment reference
- amount mismatch
- masked sender at verify stage
- confirm with valid reservation
- confirm with wrong reservation
- confirm after expiry
- confirm already-consumed transaction
- concurrent verify race
- concurrent confirm race
- same reference across different organizations
- same reference across multiple applications
- reference collision ambiguity
- transaction reserved then webhook/order failure
- reservation expires without consuming
- internal matcher and public verify API cannot consume same transaction twice
- raw source message absent from webhook response
- redirect URL allowlist enforcement
- plugin webhook replay/idempotency examples

## Revised phase plan additions
Insert after signed ingestion/deduplication:
PHASE 9A reference-aware normalization and lookup
PHASE 9B verify/reserve/confirm transaction-consumption service
PHASE 9C reservation/concurrency tests
Then continue matching/manual-review, payments/ledger/outbox/webhooks.

Add integration phases after core API is stable:
PHASE 15A WooCommerce/WordPress integration
PHASE 15B Laravel/PHP SDK/examples
P2 WHMCS + Perfex modules

## Revised P0 done criteria additions
P0 additionally requires:
- transaction can be looked up by transaction ID
- provider reference lookup works when reference exists
- verify returns masked data
- verify atomically reserves transaction
- only one active consumable reservation can exist
- confirm atomically consumes exactly once
- expired reservation cannot confirm
- consumed transaction cannot be reused by another app/order
- automatic matching uses the same canonical consumption rules
- webhooks contain normalized data, not raw message text by default
