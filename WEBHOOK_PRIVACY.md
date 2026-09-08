# Codex Guide — Webhook Privacy & Normalized Events

Do not send raw SMS/message text in normal merchant webhooks.

Webhook payload should contain normalized payment facts and identifiers only:
- payment/order/transaction IDs
- provider
- amount_minor/currency
- transaction ID
- payment/provider reference
- masked/permitted sender
- receiver mask/identifier
- timestamps
- confirmation source
- status
- safe match reason codes

Raw source text, if ever retained, must be encrypted, short-lived, opt-in/tightly scoped and auditable.

Webhook signature: HMAC-SHA256 over timestamp + '.' + exact raw JSON body. Stable event_id, unique delivery_id, timestamp replay window, secret rotation, retries and idempotent merchant examples are required.
