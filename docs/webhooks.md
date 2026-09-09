# Webhooks

Create and list application-scoped endpoints under
`/api/v1/organizations/{organization_id}/applications/{application_id}/webhooks`.
Creation and rotation return a new `whsec_` secret once; only encrypted secret
material is stored. Endpoints accept public HTTPS URLs and explicit event choices.

Each request body is deterministic UTF-8 JSON containing the stable event ID, event
type/version, API version, occurrence time, organization/application IDs and the
normalized domain payload. Raw device messages, credentials and secrets are never
included. Delivery uses these headers:

- `PayFlux-Event`
- `PayFlux-Delivery-ID` (unique for every attempt)
- `PayFlux-Timestamp`
- `PayFlux-Signature: v1=<hex HMAC-SHA256>`

The signed bytes are `<timestamp>.<exact request body>`. Merchants should reject old
timestamps, compare HMACs in constant time and process the body `event_id`
idempotently. A non-2xx response or network failure follows the fixed retry schedule:
30 seconds, 2 minutes, 10 minutes, 30 minutes, 2 hours, 8 hours and 24 hours.

Endpoint delivery history exposes status, attempt, HTTP status, safe error code and
duration without request secrets or response bodies. Authorized users can rotate or
disable an endpoint and queue a targeted redelivery. Redelivery keeps the original
body event ID while generating a new delivery ID and signature timestamp.
