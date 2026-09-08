# Hosted checkout

Each order response now includes checkout_url, built from PAYFLUX_PUBLIC_WEB_URL
and its random public UUID. Anyone holding the link can view the public order
summary; treat the link as a capability and avoid analytics/referrer leakage.
No customer phone, internal organization ID, metadata or authentication secret is
included in the summary. Only the assigned receiver's number is disclosed for
payment instructions while a device is healthy. Sender numbers remain encrypted.

The Next.js page uses a same-origin proxy. A checkout session is created server-side
and stored in an HttpOnly, SameSite=Strict cookie (Secure on HTTPS). Mutation routes
check Origin; the proxy only forwards explicitly supported checkout operations to
a fixed configured API origin. JSON forwarding is bounded at 4 KiB. Session tokens
are hashed, order/tenant-bound and expire with the order.

Sender submission locks the order. The first valid submission fixes provider,
normalized sender and receiver and enters AWAITING_PAYMENT. Identical retries are
safe; sender changes are rejected. The receiver is selected by organization,
application environment, provider, active status, recent ready device, priority,
and a soft daily receiving limit. The soft limit counts confirmed plus unexpired
pending assigned order amounts for the UTC day. Receiver locks serialize capacity
checks; busy/unavailable receivers return NO_HEALTHY_RECEIVER for retry.

SSE emits only status, with short-lived connections and polling fallback. Expiry is
derived at read time until the expiry worker is implemented. Neither browser input
nor a redirect can confirm payment. Redirect URLs are not supported/accepted yet;
callback allowlists must be added before introducing them.

**This increment enables test checkout only.** Live checkout responds FEATURE_DISABLED
until signed ingestion and atomic payment confirmation exist. The test UI explicitly
says not to send real money. Offline devices and lost connections hide payment
instructions or disable continuation. No payment success is fabricated.

Public endpoints currently have a direct-peer aggregate limit of 120 requests/minute.
Proxy-aware per-customer limits, connection budgets and load validation are still
required before production multi-merchant traffic.
