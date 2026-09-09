# Architecture

The system is a modular monolith with four runtime processes and PostgreSQL as the
shared consistency boundary:

```text
Merchant server -> FastAPI API -> PostgreSQL <- outbox worker -> Merchant webhook
Customer browser -> Next.js web -> FastAPI API
Android bridge -----------------> FastAPI API
                                      ^ email worker -> STARTTLS SMTP
```

The API owns authentication, tenancy, orders, transaction normalization, matching,
payment consumption, ledger entries and the transactional outbox. The Next.js app
keeps operator and checkout credentials in scoped HttpOnly cookies and proxies only
allowlisted operations. The Android bridge signs canonical request bytes with a
Keystore P-256 key and queues encrypted structured observations in Room.

PostgreSQL constraints and row locks enforce tenant ownership, idempotency,
single-use reservations, one canonical payment and immutable ledger history. The
worker claims outbox rows with leases and skip-locked queries, delivers signed
privacy-minimized webhooks, updates device state, expires orders and erases retained
observation payloads in bounded batches.

Deploy the API, worker and web app from one commit. Migrate before API rollout and
keep the database and Fernet key in the same tested recovery plan.
