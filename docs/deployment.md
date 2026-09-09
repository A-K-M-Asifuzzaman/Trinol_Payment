# Deployment requirements

Run the API, outbox worker, email worker and web app from the same immutable release.
Apply `alembic upgrade head` as a release step before starting the processes. Point
the API and workers at the same PostgreSQL database and supply all `PAYFLUX_`
settings through the platform secret/environment manager.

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

## Render Blueprint

`render.yaml` provisions the Singapore-region API from `main`, backed by a Neon
PostgreSQL database in Singapore. Vercel deploys `apps/web` and proxies its server
routes to the Render API. The showcase API instance also runs the combined
outbox/email worker because Render does not offer free worker services. Before
applying it, generate a Fernet key with the command in
`.env.example`, then fill every `sync: false` value. Set API/web URLs to their final
HTTPS Render or custom-domain URLs and set CORS to a JSON list containing only the
web origin. Use real STARTTLS SMTP credentials.

The committed Blueprint combines the API and both consumers in one instance to fit
the free showcase plan. Split them into separate Render services before live traffic.
Before live traffic, select paid service and PostgreSQL plans that meet the approved uptime,
backup, point-in-time recovery and capacity targets; free PostgreSQL is temporary.
The free API instance migrates before starting Uvicorn. When upgrading to a paid
service, move `alembic upgrade head` to Render's pre-deploy command so a failed
migration cannot replace the serving release.

After the first deployment, run:

```sh
python3 scripts/verify_deployment.py https://API_HOST https://WEB_HOST
```

Then complete the go-live checklist and the disposable k6 capacity run. The
Blueprint keeps live device ingestion gated; deploying infrastructure does not
authorize provider parsing.
