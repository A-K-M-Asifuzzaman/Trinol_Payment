# Laravel integration

Requires PHP 8.1+ and Laravel 10–12. Install `payflux/laravel`, publish
`payflux-config`, and set `PAYFLUX_API_URL`, `PAYFLUX_API_KEY`, and
`PAYFLUX_WEBHOOK_SECRET`. The provider injects the server-only `PayFlux\Client`.

Create orders in a controller with a stable cart/order ID as the idempotency key.
For webhooks, read `$request->getContent()` before decoding, pass the raw body and
`$request->headers->all()` to `PayFlux\Webhook::verify()`, and insert `event_id` into
a unique database column in the same transaction as fulfillment. Return 2xx for an
already processed event. Never fulfill from a browser return route.

Test with `pf_test_` credentials and the simulator. Safe diagnostics may record the
HTTP status, stable error code, and request ID; do not log headers or bodies. Package
removal does not delete merchant orders or event records.
