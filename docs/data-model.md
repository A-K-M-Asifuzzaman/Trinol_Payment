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
order changes. Append-only database enforcement and the payment ledger arrive with
the ledger phase; current audit storage must not be described as tamper-proof.

Migrations are explicit Alembic revisions. Never replace them with create_all in
production. Reversible migration tests run only against an isolated database.
