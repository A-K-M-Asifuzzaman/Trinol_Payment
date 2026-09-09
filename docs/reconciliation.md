# Matching and reconciliation

Signed ingestion runs the deterministic matcher in the same database transaction
that stores a new canonical transaction. Automatic confirmation requires one and
only one eligible order with the same organization, environment, receiver, exact
amount, normalized sender, compatible provider, compatible payment reference, and
payment window. The matcher reserves and consumes through the same domain functions
as the merchant verification API.

Multiple exact candidates, reference conflicts, wrong amounts, wrong senders, and
uncertain or late observations create an open reconciliation case. Unmatched
transactions remain `AVAILABLE` and receive a `TRANSACTION_UNMATCHED` ledger entry;
they are not deleted or silently ignored. Cases expose stable reason codes,
conflicts, candidate order IDs, and their resolution state.

Users with `transactions.review` can annotate a case, mark evidence unrelated, or
manually associate it with an order from the same organization, environment and
receiver. Manual association may approve amount or sender differences, records the
operator and note, and uses the canonical single-consumption path. An incorrect
manual association can be reversed: the payment and ledger history remain, the
transaction becomes rejected, and an unexpired order becomes eligible again.

Database uniqueness and row locks enforce one payment per provider transaction and
one currently confirmed payment per order. PostgreSQL race tests cover parallel
verification, parallel confirmation, and automatic-matcher versus public API
consumption.

The operator workspace is available at `/reconciliation`. It discovers only the
signed-in user's organizations and sends reconciliation actions through the Next.js
server proxy. Access and refresh tokens remain in HttpOnly, SameSite cookies; the
proxy validates request origins, action names, UUID paths, and request body size.
