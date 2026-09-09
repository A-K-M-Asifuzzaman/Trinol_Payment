# Deployment requirements

Run the API and outbox worker from the same immutable release. Apply `alembic upgrade
head` as a release step before starting either process. Point both processes at the
same PostgreSQL database and supply all `PAYFLUX_` settings through the platform
secret/environment manager.

Production mode validates HTTPS public URLs and CORS origins, strong JWT/encryption
keys, and STARTTLS SMTP during startup. Terminate TLS at a trusted load balancer,
forward only from known proxy networks and preserve the direct client address there;
the application deliberately ignores untrusted forwarded headers.

Use at least two API instances behind health checks on `/health` and dependency
checks on `/ready`. Workers use PostgreSQL skip-locked leases and may run in parallel.
Monitor dead outbox rows, failed webhook deliveries, database connections, response
latency, device availability and observation-redaction progress.

Back up PostgreSQL and the exact Fernet key together under separate access control.
Test a restore before launch and on a schedule. Losing the key makes encrypted
receiver data unrecoverable; replacing it without a controlled re-encryption
migration makes existing ciphertext unreadable.

After the retention worker erases an observation payload, migration
`1f8726dce122` cannot be downgraded because the erased value cannot be restored.
Roll forward or restore a pre-migration backup; the downgrade aborts instead of
silently deleting observation audit records.
