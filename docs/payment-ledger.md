# Payments and ledger

A payment is the canonical result of consuming one normalized transaction. It is
separate from its order and retains the transaction, application, amount, currency,
provider, confirmation time and current status. Database uniqueness prevents one
transaction from creating multiple payments, while a partial unique index permits
only one confirmed payment per order.

Authorized organization members can list payments at
`GET /api/v1/organizations/{organization_id}/applications/{application_id}/payments`
and retrieve one payment at the same path with `/{payment_id}`. The detail response
includes the matching method, reason codes and ordered ledger events linked to the
payment, transaction or order. Both routes verify membership, `payments.read`, the
application boundary and every path identifier.

Ledger entries are inserted in the same transaction as their state change. A
PostgreSQL trigger rejects updates, deletes and truncation so normal application
connections can only append history. Migration owners can disable or remove the
trigger for controlled schema operations and disaster recovery. This is database
append-only enforcement, not a cryptographic tamper-evidence claim.
