# Transaction verification and consumption

Server integrations authenticate with an application API key. Create the key with
`transactions.read` and `orders.write`; its secret is shown once and stored only as
a SHA-256 digest. Keys are bound to one organization, application and test/live
environment and can be revoked immediately.

`POST /api/v1/transactions/verify` accepts exactly one transaction selector
(`transaction_id`, `provider_transaction_id`, or `payment_reference`) plus
`expected_amount_minor`. Provider, receiver and expected sender can disambiguate a
reference. A successful call atomically changes `AVAILABLE` to `RESERVED` and
returns a short-lived reservation token. The response includes masked sender data
and never includes a raw device observation.

`POST /api/v1/transactions/confirm` requires the transaction ID, exact amount,
reservation ID and token. An optional order ID attaches the payment only when the
order belongs to the same application and its amount, receiver, sender, provider
and reference constraints match. Confirmation atomically creates the canonical
payment, match record, ledger entry, audit record, usage record and normalized
outbox event, then changes the transaction to `CONSUMED`. A consumed transaction
or confirmed order cannot be used again.

Expired reservations release the transaction for a new verification. The TTL is
configured with `PAYFLUX_RESERVATION_TTL_SECONDS` (30–300 seconds, default 60).
PostgreSQL row locks and a partial unique index enforce one active reservation per
transaction; race behavior is validated separately in Phase 9C.
