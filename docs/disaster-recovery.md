# Disaster recovery

Set business-approved recovery point and recovery time targets before launch. Use
managed PostgreSQL encrypted backups and point-in-time recovery; export the exact
Fernet key into separate protected recovery material. A database restored without
that key cannot decrypt receiver data.

For each restore drill:

1. Restore into an isolated network and attach the matching Fernet key.
2. Start the release matching the backup schema, run `/ready`, then migrate forward.
3. Compare organization, order, payment, ledger and pending-outbox counts with the
   source checkpoint. Verify a sample receiver decrypts and remains masked in output.
4. Keep webhooks disabled while inspecting pending events, then resume workers and
   confirm event-ID deduplication at merchants.
5. Rotate credentials exposed by the incident, record measured data loss/downtime,
   and destroy the isolated copy under the retention policy.

Run a restore drill before launch and at least quarterly. Alert on failed backups,
replication lag, database capacity and dead outbox rows.
