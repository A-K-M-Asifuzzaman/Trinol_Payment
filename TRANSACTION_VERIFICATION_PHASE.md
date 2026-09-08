# Codex Phase Guide — Verify → Reserve → Confirm/Consume

Read MASTER_PROMPT.md first.

Implement a canonical transaction-consumption subsystem for personal-MFS device-observed transactions.

Goals:
1. `AVAILABLE -> RESERVED -> CONSUMED` transaction usability state.
2. `POST /api/v1/transactions/verify` supporting lookup by transaction ID or supported payment/provider reference plus expected amount.
3. Atomic reservation with TTL and one-consumable-reservation invariant.
4. Masked sender data at verify stage.
5. `POST /api/v1/transactions/confirm` that consumes exactly once.
6. Reservation expiry/cancellation without losing the transaction.
7. Shared domain service used by both public API and automatic matcher.
8. Immutable ledger/audit/outbox integration.
9. No raw SMS returned by default.

Use PostgreSQL row locks/constraints. Do not rely on in-memory mutexes.

Required tests:
- parallel verify race
- parallel confirm race
- already consumed
- wrong amount
- wrong reservation
- expired reservation
- reference collision
- cross-tenant lookup
- masked verify response
- internal matcher/public API double-consume race

Run migrations, API tests, lint/type checks, update IMPLEMENTATION_PLAN.md, commit and push only after passing.
