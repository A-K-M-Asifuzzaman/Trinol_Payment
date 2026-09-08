# Matching / Reconciliation Specialist Prompt

Focus deeply on the transaction reconciliation and matching engine.

Never implement naive amount-only auto matching.

Automatic matching must consider organization, application where relevant, receiver account, provider, exact amount, normalized sender, order state/time window, transaction uniqueness, duplicate device observations and candidate ambiguity.

Required invariants:
1. One provider transaction can never confirm two orders.
2. One order can never be confirmed twice.
3. No transaction may cross tenant boundaries.
4. Two devices submitting the same transaction concurrently produce one canonical transaction/payment.
5. Ambiguous matches go to manual review.
6. Late/unmatched legitimate transactions never silently disappear.

Use DB unique constraints, transactions and row locking—not only Python checks.

Implement exact match, different sender, wrong amount, same-amount different-sender, identical candidate ambiguity, duplicate, late/expired, unmatched, manual match/reversal, two-device concurrency and tenant tests.

Build the reconciliation backend and UI. Do not mark the phase complete until critical matching/concurrency tests pass. Update docs, commit and push.

## V2 additions
Add reference-aware matching and canonical transaction-consumption rules.

Before an auto-match becomes a confirmed payment, it must use the same authoritative consume operation as the public verify/reserve/confirm API. This prevents one transaction being consumed simultaneously by automatic reconciliation and a merchant backend verification call.

Test transaction/reference collisions, concurrent reservation, reservation expiry and internal-vs-public consumption races.
