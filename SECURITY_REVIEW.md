# Security Review Prompt

Perform a security-focused review and FIX issues you can verify.

Review:
- tenant isolation / IDOR
- password hashing / session security / refresh reuse
- API key hashing/scopes
- device key authentication
- nonce/timestamp replay protection
- device revocation
- idempotency
- transaction deduplication
- DB race conditions and payment atomicity
- immutable ledger integrity
- transactional outbox
- webhook HMAC/timestamp/retries/secret rotation
- test/live isolation
- simulator disabled in live
- CORS/rate limiting/security headers
- log redaction
- sensitive phone encryption/masking
- Android privacy/offline behavior
- migration safety
- error/stack-trace leakage
- dependency/CI checks

Add tests for cross-tenant access, malformed events, replay, duplicate nonce, wrong organization API key, webhook signature modification, oversized metadata and concurrency.

Do not claim direct official bKash/Nagad verification for personal-account events. Do not create permission/security bypasses.

Run all relevant checks, fix regressions, update `SECURITY.md` and go-live docs, commit and push.

## V2 review items
- reservation token stored hashed
- active reservation uniqueness
- reservation enumeration resistance
- verify response masks sender
- confirm cannot cross app/tenant
- consumed transaction immutable
- reference lookup scoped correctly
- raw source excluded from normal webhook/API
- redirect callback origin allowlist
- plugins keep secrets server-side
