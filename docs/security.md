# Security status

Implemented and tested: Argon2id, expiring JWTs checked against server sessions,
hashed refresh secrets, rotation/reuse revocation, row locks for auth concurrency,
single-use hashed invitations, centralized capabilities, tenant-scoped queries,
composite ownership constraints, receiver encryption, keyed phone deduplication,
strict integer amounts, idempotency uniqueness, metadata/body size limits, safe
error envelopes, no request-body/secret logs, CORS allowlist and response headers.

Production remains blocked on the later phases: email recovery delivery, secure web
session integration, device identity and replay handling, transaction consumption,
ledger/outbox, webhooks, API keys, broader rate limiting, encryption key rotation,
operational backups, load validation and deployment hardening. Do not use this
initial increment for live payment confirmation.

Never collect OTP/PIN/password messages, contacts, inbox history or private app data.
Never describe personal-MFS device observations as official provider verification.

Store JWT and Fernet keys in environment/secret storage. Back up the encryption key
securely with database recovery procedures: losing it loses access to receiver
numbers. Rotating it currently requires a controlled re-encryption and re-fingerprint
migration; do not simply replace it on a running database.
