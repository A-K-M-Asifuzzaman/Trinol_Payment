import { verifyWebhook } from "@payflux/sdk";

export async function POST(request: Request) {
  const secret = process.env.PAYFLUX_WEBHOOK_SECRET;
  if (!secret) return new Response(null, { status: 503 });
  const rawBody = await request.text();
  try {
    const event = verifyWebhook(rawBody, request.headers, secret);
    if (event.event_type === "payment.confirmed") {
      // Insert event.event_id into a UNIQUE column before fulfillment in production.
      console.log("verified payment", event.event_id, event.payment_id);
    }
    return new Response(null, { status: 204 });
  } catch {
    return new Response(null, { status: 400 });
  }
}
