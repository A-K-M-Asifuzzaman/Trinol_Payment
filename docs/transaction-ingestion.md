# Signed transaction ingestion

`POST /api/v1/devices/events` uses the same P-256 request envelope, timestamp window,
nonce replay protection and revocation checks as heartbeat. The exact JSON body is
signed before upload. A paired device may submit only for a receiver bound to that
device and matching provider. Test observations use `source=SIMULATOR`. All live
receiver ingestion returns `FEATURE_DISABLED` until authorized provider samples and
physical-device parser checks exist.

Accepted fields are event/receiver IDs, provider, normalized sender, integer BDT
minor units, optional provider transaction/payment reference, occurred time, SHA-256
source hash, parser version, confidence and source. Extra fields such as raw message
text are rejected. Ordinary responses return a masked sender and omit source hashes
and encrypted observation content.

Each device event ID is idempotent: the same normalized payload returns the original
transaction; a changed payload returns `IDEMPOTENCY_CONFLICT`. A provider transaction
ID or receiver/source hash identifies the canonical transaction. Two devices racing
the same observation produce one canonical transaction and two observation records.
Conflicting evidence marks the transaction REVIEW with `DUPLICATE_CONFLICT` rather
than changing financial facts.

Missing provider IDs, uncertain parsers/confidence, future or late times and disabled
receivers enter REVIEW with explicit reason codes. Similar observations without a
strong ID remain separate and get `POSSIBLE_DUPLICATE`; they are never merged using
amount alone. The next phase owns reservations and the only path from AVAILABLE to
CONSUMED.

## Reference-aware lookup

Authorized users can POST to
`/api/v1/organizations/{organization_id}/applications/{application_id}/transactions/lookup`
with exactly one of canonical `transaction_id`, `provider_transaction_id`, or
`payment_reference`, plus the expected amount. Provider, receiver and expected
sender are optional narrowing evidence. Lookup is scoped to the organization and
the application's test/live environment. References are normalized to uppercase
but never assumed unique. Multiple matching rows return `TRANSACTION_AMBIGUOUS`;
wrong amounts return `AMOUNT_MISMATCH`; masked output follows the transaction API.
