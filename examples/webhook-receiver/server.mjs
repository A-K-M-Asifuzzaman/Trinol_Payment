import { createServer } from "node:http";
import { verifyWebhook } from "@payflux/sdk";

const secret = process.env.PAYFLUX_WEBHOOK_SECRET;
if (!secret) throw new Error("Set PAYFLUX_WEBHOOK_SECRET");

// ponytail: in-memory idempotency is for this single-process example; use a durable unique key in production.
const fulfilled = new Set();

createServer(async (request, response) => {
  if (request.method !== "POST" || request.url !== "/webhooks/payflux") {
    response.writeHead(404).end();
    return;
  }
  const chunks = [];
  for await (const chunk of request) chunks.push(chunk);
  const rawBody = Buffer.concat(chunks);
  try {
    const event = verifyWebhook(rawBody, request.headers, secret);
    if (event.event_type === "payment.confirmed" && !fulfilled.has(event.event_id)) {
      // Fulfill from trusted event fields or query PayFlux server-side before shipping.
      console.log("fulfill", event.event_id, event.payment_id);
      fulfilled.add(event.event_id);
    }
    response.writeHead(204).end();
  } catch {
    response.writeHead(400).end();
  }
}).listen(Number(process.env.PORT ?? 8787), () => console.log("Webhook receiver on :8787"));
