# Security status

Implemented and tested: Argon2id, expiring JWTs checked against server sessions,
hashed refresh secrets, rotation/reuse revocation, row locks for auth concurrency,
single-use hashed invitations, centralized capabilities, tenant-scoped queries,
composite ownership constraints, receiver encryption, keyed phone deduplication,
strict integer amounts, idempotency uniqueness, metadata/body size limits, safe
error envelopes, no request-body/secret logs, CORS allowlist and response headers.

Checkout/device additions implement scoped HttpOnly checkout cookies, mutation
origin checks, signed P-256 pairing/heartbeats/events, nonce replay rejection,
expiry, revocation, device-health routing, canonical deduplication and encrypted
observation retention. Live checkout and live ingestion remain disabled.

Production remains blocked on the later phases: production SMTP configuration,
dashboard session integration, transaction consumption,
ledger/outbox, webhooks, API keys, broader rate limiting, encryption key rotation,
operational backups, load validation and deployment hardening. Do not use this
initial increment for live payment confirmation.

Never collect OTP/PIN/password messages, contacts, inbox history or private app data.
Never describe personal-MFS device observations as official provider verification.

Store JWT and Fernet keys in environment/secret storage. Back up the encryption key
securely with database recovery procedures: losing it loses access to receiver
numbers. Rotating it currently requires a controlled re-encryption and re-fingerprint
migration; do not simply replace it on a running database.

Recovery uses purpose-bound single-use codes, an encrypted email queue and TLS SMTP.
Android stores signing/encryption keys in Keystore and encrypted structured events
in Room; it has no SMS/notification/contact collection permissions.
