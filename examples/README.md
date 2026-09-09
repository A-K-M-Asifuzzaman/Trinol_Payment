# Merchant examples

- `node/create-order.mjs` creates an idempotent order with `@payflux/sdk`.
- `python/create_order.py` shows the same server-side flow using only Python's
  standard library.
- `webhook-receiver/server.mjs` verifies exact webhook bytes and demonstrates
  event-ID idempotency. Replace its in-memory set with a durable unique database
  constraint before production use.
- `nextjs` is a runnable merchant app. Its browser calls a local Route Handler, so
  the PayFlux API key never enters browser JavaScript. Its webhook Route Handler
  verifies the raw body before fulfillment.
- `php` shows the same server-side create-order and exact-body webhook flow using
  `payflux/sdk`.

From the repository root, run `npm install` and `npm run build --workspace
packages/sdk-js`. Set `PAYFLUX_API_KEY`; set `PAYFLUX_API_URL` for a non-default API.
The webhook examples additionally require `PAYFLUX_WEBHOOK_SECRET`.

WordPress, WooCommerce, and Laravel packages with installation and test-mode guides
are under `integrations/`.

For the Next.js example:

```sh
cp examples/nextjs/.env.example examples/nextjs/.env.local
npm run dev --workspace examples/nextjs
```
