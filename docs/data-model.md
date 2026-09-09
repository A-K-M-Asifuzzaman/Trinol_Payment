# Data model — initial implementation

Users have organization memberships with centrally checked roles. Applications
belong to one organization and one immutable test/live environment. Sessions belong
to users; each rotating refresh session carries a revocable family ID.

Receiver accounts belong to organizations and an environment, support only PERSONAL
and DEVICE_EVENT, and start PENDING_DEVICE. Phone canonicalization occurs before
encryption and keyed deduplication. A unique organization/environment/provider/phone
fingerprint prevents equivalent formatted numbers creating duplicate accounts.

Orders belong to an application and its organization, enforced through a composite
foreign key. Amounts are integer BDT paisa with database and API bounds. Unique
application/idempotency-key constraints serialize retries. The stored canonical
request hash distinguishes exact retries from changed payloads. Payment references
are optional, case-normalized and not globally unique.

Audit records cover the implemented account, application, invitation, receiver and
order changes. Application API keys retain only a digest and explicit scopes.
Transaction reservations bind one application to one canonical transaction and a
hashed short-lived token; a partial unique index permits one active reservation.

Confirmation creates a single payment per transaction and per order. Payment match,
ledger, audit, usage and normalized outbox rows share the same database transaction.
PostgreSQL triggers reject updates, deletes and truncation of ledger entries. Normal
application roles therefore have an append-only payment history; database owners
retain the operational ability to change schema and disable triggers.

Reconciliation cases provide one durable decision record per canonical transaction,
including reason codes, conflicts, candidate orders, operator notes and resolution.
Payments retain unique transaction ownership. A partial unique index permits only
one currently confirmed payment per order while preserving reversed payment history.

Migrations are explicit Alembic revisions. Never replace them with create_all in
production. Reversible migration tests run only against an isolated database.
