# `@payflux/sdk`

Server-side TypeScript client for the PayFlux v1 merchant API. It has no runtime
dependencies and requires Node.js 20 or newer.

```ts
import { randomUUID } from "node:crypto";
import { PayFluxClient } from "@payflux/sdk";

const payflux = new PayFluxClient(process.env.PAYFLUX_API_KEY!, "https://api.example.com");
const order = await payflux.createOrder({ amount_minor: 50000 }, randomUUID());
console.log(order.checkout_url);
```

Keep API keys and webhook secrets on the server. `verifyWebhook` checks the exact raw
body, timestamp tolerance and HMAC with a constant-time comparison before parsing
JSON. Store each verified `event_id` in a durable unique column before fulfillment.
