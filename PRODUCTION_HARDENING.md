# Production Hardening Prompt

Perform a production-readiness review of Trinol Payment. Do not merely list problems; inspect and fix everything reasonably fixable.

Validate authentication, tenant isolation, API keys, device signatures/replay, idempotency, DB races, deduplication, payment confirmation atomicity, ledger/outbox integrity, webhook signing/retries, rate limiting, CORS/security headers, log redaction, privacy, Android offline reliability, test/live separation, production simulator disabling, migrations, backup guidance, health/readiness, structured errors, CI and deployment configuration.

Run complete backend/web/Android test and build suites. Add lightweight load tests for 100 organizations, 1,000 active checkouts, ingestion bursts and webhook delivery. Fix regressions.

Update `SECURITY.md`, deployment docs and `docs/go-live-checklist.md` with only genuine remaining external limitations (provider policy, Android permission/distribution requirements, real credentials, etc.). Commit and push validated hardening work.

## V2 verification hardening
Audit the `AVAILABLE -> RESERVED -> CONSUMED` state machine, transaction_reservations table, reservation TTL, row locking, partial unique constraints and cross-application access.

Verify that automatic reconciliation and public transaction confirmation share one canonical consume primitive. Confirm that raw source messages do not leak through API/webhook/logs. Test redirect URL allowlists and metadata size limits.
