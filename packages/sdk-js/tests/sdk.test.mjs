import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import test from "node:test";
import { PayFluxClient, PayFluxError, verifyWebhook } from "../dist/index.js";

test("creates an idempotent order without exposing the key", async () => {
  const calls = [];
  const client = new PayFluxClient("pf_test_example", "http://api.test", async (url, init) => {
    calls.push({ url, init });
    return new Response(JSON.stringify({ id: "order-1" }), { status: 201 });
  });
  assert.deepEqual(await client.createOrder({ amount_minor: 50000 }, "cart-7"), {
    id: "order-1",
  });
  assert.equal(calls[0].url, "http://api.test/api/v1/orders");
  assert.equal(calls[0].init.headers["Idempotency-Key"], "cart-7");
  assert.equal(calls[0].init.headers.Authorization, "Bearer pf_test_example");
});

test("returns the stable API error code and request ID", async () => {
  const client = new PayFluxClient("pf_test_example", "http://api.test", async () =>
    new Response(JSON.stringify({ error: { code: "FORBIDDEN", request_id: "req-1" } }), {
      status: 403,
    }),
  );
  await assert.rejects(client.listOrders(), (error) => {
    assert(error instanceof PayFluxError);
    return error.code === "FORBIDDEN" && error.requestId === "req-1";
  });
});

test("verifies exact webhook bytes and rejects tampering or stale timestamps", () => {
  const body = '{"event_id":"evt-1","event_type":"payment.confirmed"}';
  const timestamp = "2000";
  const secret = "whsec_example";
  const signature = createHmac("sha256", secret).update(`${timestamp}.${body}`).digest("hex");
  const headers = {
    "PayFlux-Timestamp": timestamp,
    "PayFlux-Signature": `v1=${signature}`,
  };
  assert.equal(verifyWebhook(body, headers, secret, 300, 2001).event_id, "evt-1");
  assert.throws(() => verifyWebhook(`${body} `, headers, secret, 300, 2001));
  assert.throws(() => verifyWebhook(body, headers, secret, 300, 2400));
});
