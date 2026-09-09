# WordPress integration

Requires WordPress 6.4+ and PHP 8.1+. Copy `payflux/` into `wp-content/plugins`,
activate it, and configure the API URL, a test or live server key, and webhook
secret under **Settings → PayFlux**. Add
`[payflux_checkout amount_minor="50000" reference="INV-42"]` to a page.

Create a `payment.confirmed` endpoint at
`https://your-site.example/wp-json/payflux/v1/webhook`. The plugin validates the
exact body, timestamp, and signature, stores the event ID once, then dispatches the
`payflux_payment_confirmed` WordPress action. Fulfillment code must run from that
action or a server-side order query, never from the checkout link or redirect.

Use `pf_test_` keys for the simulator walkthrough and replace both key and webhook
secret when moving to live. API failures return a generic customer message and never
print credentials. Uninstall removes settings and processed-event markers.
