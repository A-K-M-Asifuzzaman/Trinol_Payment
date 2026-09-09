# Idempotency

Order creation requires an `Idempotency-Key` header of 1–128 visible ASCII
characters. Reuse the same key for retries of one logical merchant operation. The
API returns the original order when the body is identical and returns
`IDEMPOTENCY_CONFLICT` when the same key is reused with different input.

Device observations use their signed device/event identity and normalized evidence
for deduplication. Transaction reservations and database uniqueness prevent one
transaction or order from producing multiple canonical payments.

Webhook delivery IDs change on each attempt; the body `event_id` remains stable.
Merchant handlers must store `event_id` under a unique database constraint and
acknowledge repeated deliveries without fulfilling twice.
