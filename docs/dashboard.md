# Operations dashboard

The dashboard at `/dashboard` uses the same server-side session proxy as the
reconciliation desk. Access and refresh tokens remain in HttpOnly, SameSite cookies;
browser JavaScript receives only tenant-scoped operational data.

The overview supports organization and test/live switching. It shows confirmed
amount/count, eligible pending orders, open review cases, unmatched value, seven-day
volume, provider distribution, recent masked transactions, webhook success, paired
device readiness and queue depth. The latest payment timeline joins durable order,
checkout, transaction, reconciliation, payment, outbox and successful-delivery
timestamps without returning encrypted sender or raw device content.

The responsive shell uses native controls and CSS charts without another frontend
dependency. Overview and Reconciliation are active routes in this phase. Remaining
sidebar destinations are visibly noninteractive until their owning phases ship.
