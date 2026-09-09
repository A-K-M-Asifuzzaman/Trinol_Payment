# Privacy

Collect the minimum normalized payment facts needed for reconciliation. Receiver
and sender values are encrypted at rest and masked in normal API, CSV, dashboard and
webhook output. Request logs retain method, route, request ID and source address;
they exclude authorization headers, query strings and bodies.

Encrypted observation payloads are erased after
`PAYFLUX_SENSITIVE_RETENTION_DAYS` (30 by default). Canonical transaction facts,
deduplication hashes, payment records, immutable ledger history and audit outcomes
remain for financial integrity. Operators must set the retention period and backup
retention under their legal and contractual obligations.

Access to production data, encryption keys, backups and webhook secrets belongs in
separate least-privilege roles. Handle deletion or subject requests through an
audited operator procedure that preserves records the organization must legally
retain.
