import { randomUUID } from "node:crypto";
import { PayFluxClient } from "@payflux/sdk";

const apiKey = process.env.PAYFLUX_API_KEY;
if (!apiKey) throw new Error("Set PAYFLUX_API_KEY");

const payflux = new PayFluxClient(apiKey, process.env.PAYFLUX_API_URL ?? "http://localhost:8000");
const order = await payflux.createOrder(
  {
    amount_minor: 50000,
    description: "Example order",
    reference: "merchant-order-1001",
  },
  randomUUID(),
);

console.log({ order_id: order.id, checkout_url: order.checkout_url });
