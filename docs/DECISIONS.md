# Decisions

- Use the requested FastAPI/SQLAlchemy/PostgreSQL modular monolith and Next.js 16.
- Lock Python dependencies with uv and JavaScript dependencies with npm.
- Create modules when their phase starts; implemented packages must have executable
  validation before their reserved directories are considered complete.
- Database changes use Alembic. Tests use a separate PostgreSQL database.
- Generate request IDs internally and do not echo invalid request bodies or log
  exception parameters. Disable Uvicorn access logs to avoid query-string leaks.
- Frontend Phase 0 exposes a health route only. Checkout and dashboard visual
  implementation belongs to phases 5/13; test checkout now implements phase 5.
- API sessions and payment transactions are organization-scoped; application
  environment is part of data ownership from the first schema onward.
- Receivers store Fernet ciphertext and a keyed phone fingerprint; responses expose
  last4 only. Routing requires a paired device with recent healthy state.
- Order environment derives from its immutable application. Composite foreign keys
  prevent attaching an order to an application in a different organization.
- Order idempotency uses PostgreSQL INSERT ON CONFLICT and a canonical request hash.
  Caller-supplied payment references are case-normalized and never assumed unique.
- Payment confirmation uses one consume service that creates the canonical payment,
  ledger and outbox rows in the same transaction before applying CONFIRMED.
- Checkout is a capability link with scoped hashed session tokens. Next.js stores
  session secrets in HttpOnly cookies and checks Origin for mutations. No redirects
  or customer-submitted confirmation paths exist.
- Pairing and critical device requests use P-256/SHA-256 for Android Keystore
  compatibility. Timestamp, nonce, method, path and body binding are documented in
  device-security.md; future ingestion must reuse authenticate_device.
- UI uses native controls and CSS for the compact checkout. No form/chart/UI
  dependencies were added before they are needed by dashboard work.
- Live checkout and ingestion remain hard-disabled until authorized provider parsing
  is validated on a physical device. The built-in transaction simulator is test-only.

## Merchant SDK

Keep `@payflux/sdk` server-only because it handles secret API keys and webhook
secrets. Use platform `fetch` and Node crypto with no runtime dependencies. Sign and
verify exact webhook bytes before JSON parsing; merchant examples treat the stable
event ID as the fulfillment idempotency key.

## Account recovery

Reuse Fernet encryption and PostgreSQL for purpose-bound recovery codes and email
jobs. SMTP uses Python stdlib with STARTTLS; production credentials stay external.
Email a code rather than embedding credentials in request URLs. Serialize login
with reset on the user row to prevent issuing a fresh session for an old password.

## Android bridge

Use native Compose Material controls, Room, WorkManager and Android Keystore.
Bounded platform HTTP calls avoid adding a second client/serialization framework.
Google code scanner provides optional QR capture; manual pairing needs no scanner.
Provider parsing is explicitly test-fixture-only pending authorized samples; never
invent support for real provider messages. Foreground health refresh is lifecycle
bound; Android periodic work cannot guarantee sub-minute background availability.

## Signed transaction ingestion

Serialize ingestion per organization with a PostgreSQL row lock, then use database
uniqueness for provider IDs, source hashes and device event IDs. Move to provider
identity advisory locks when one tenant's ingestion throughput makes the organization
lock measurable. Conflicting duplicate evidence moves the canonical transaction to
REVIEW and creates a risk event. Observations without a provider transaction ID stay
as separate REVIEW records when amount/sender/time fingerprints collide; weak
evidence never merges money. Encrypted observations support audit, while list/detail
APIs expose only masked sender data. Live ingestion stays gated until authorized
provider parsing has physical-device validation.

Reference lookup remains a shared read-only domain function in 9A. It requires one
strong selector and expected amount, and applies optional provider/receiver/sender
evidence before deciding uniqueness. Application environment and organization scope
are mandatory. Reservation and consumption will call the same function in 9B.

Verification keys are application-bound, stored as hashes and reveal their secret
once. Verification locks the canonical transaction and uses a PostgreSQL partial
unique index for one active reservation. Confirmation routes through one shared
consume function and flushes the payment before dependent ledger rows so every
payment-side effect commits in the same transaction. Outbox payloads are normalized
and contain masked sender data rather than encrypted or raw device observations.

Automatic matching is a strict evidence filter rather than a score threshold. One
eligible order must match organization, environment, receiver, amount, sender,
provider, reference constraints and time window. Every other legitimate outcome is
stored as an explainable reconciliation case. Manual approval may resolve amount or
sender contradictions but never tenant, environment, receiver, single-transaction,
or single-current-payment invariants. Reversal preserves payment and ledger history,
rejects the used transaction, and releases only the order for another payment.

## Production hardening

Use PostgreSQL counters for limits so multiple API instances share enforcement.
Keep direct-peer identity until the deployment has an explicit trusted-proxy policy.
Erase encrypted observation payloads in bounded worker batches after 30 days while
retaining canonical transaction, deduplication and audit facts. Abort a schema
downgrade after erasure because the removed value cannot be reconstructed safely.
