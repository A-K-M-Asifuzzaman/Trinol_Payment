import { randomUUID } from "node:crypto";
import { PayFluxClient, PayFluxError } from "@payflux/sdk";

export async function POST(request: Request) {
  const apiKey = process.env.PAYFLUX_API_KEY;
  if (!apiKey) return Response.json({ error: "Server is not configured" }, { status: 503 });
  const input = (await request.json()) as { amount_minor?: unknown };
  if (!Number.isInteger(input.amount_minor) || Number(input.amount_minor) <= 0) {
    return Response.json({ error: "Enter a valid amount" }, { status: 422 });
  }
  try {
    const client = new PayFluxClient(
      apiKey,
      process.env.PAYFLUX_API_URL ?? "http://localhost:8000",
    );
    const order = await client.createOrder(
      { amount_minor: Number(input.amount_minor), description: "Next.js example order" },
      randomUUID(),
    );
    return Response.json({ id: order.id, checkout_url: order.checkout_url }, { status: 201 });
  } catch (error) {
    const requestId = error instanceof PayFluxError ? error.requestId : undefined;
    return Response.json({ error: "Payment service unavailable", request_id: requestId }, { status: 502 });
  }
}
