# Analytics and finance exports

`GET /api/v1/organizations/{organization_id}/analytics` returns tenant-scoped
operational metrics for `environment=test|live`. The default window is the last 30
days. Optional RFC 3339 `from` and `to` query parameters support windows up to 366
days.

The response includes confirmed amount/count, order confirmation rate, reconciliation
manual-review rate, unmatched value, average confirmation time, provider and receiver
distribution, webhook success rate and historical device uptime. Uptime uses
privacy-minimal readiness samples: each healthy heartbeat covers the configured
online window, capped at the device's eligible lifetime and the requested range.

`GET /api/v1/organizations/{organization_id}/analytics/payments.csv` exports at most
10,000 payment rows for the same environment and date window. It contains payment,
application, order and transaction IDs, provider, integer minor-unit amount,
currency, state and confirmation time. Sender data, receiver phone data, metadata,
API keys and webhook secrets are excluded.

Both routes require organization membership and `analytics.read`. Application IDs
come from the selected tenant and environment; the client cannot supply ownership
scope directly.
