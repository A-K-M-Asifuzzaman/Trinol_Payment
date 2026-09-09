import http from "k6/http";
import { check, fail, sleep } from "k6";

const base = (__ENV.PAYFLUX_API_URL || "http://localhost:8000").replace(/\/$/, "");
const webhookUrl = __ENV.PAYFLUX_LOAD_WEBHOOK_URL;

export const options = {
  scenarios: {
    active_checkouts: {
      executor: "shared-iterations",
      exec: "checkoutTraffic",
      vus: 50,
      iterations: 1000,
      maxDuration: "2m",
    },
    ingestion_burst: {
      executor: "shared-iterations",
      exec: "ingestionBurst",
      startTime: "20s",
      vus: 50,
      iterations: 1000,
      maxDuration: "3m",
    },
    ...(webhookUrl
      ? {
          webhook_delivery: {
            executor: "shared-iterations",
            exec: "webhookDelivery",
            startTime: "50s",
            vus: 20,
            iterations: 100,
            maxDuration: "3m",
          },
        }
      : {}),
  },
  thresholds: {
    http_req_failed: ["rate<0.01"],
    http_req_duration: ["p(95)<1000"],
  },
};

function json(method, path, body, token, headers = {}) {
  return http.request(method, `${base}${path}`, JSON.stringify(body), {
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...headers,
    },
  });
}

export function setup() {
  const fixtures = [];
  const run = `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  for (let organization = 0; organization < 100; organization += 1) {
    const registered = json("POST", "/api/v1/auth/register", {
      email: `load-${run}-${organization}@example.com`,
      password: "Load-test-only-password-123!",
      organization_name: `Load ${organization}`,
    });
    if (registered.status !== 201) fail(`registration failed: ${registered.status}`);
    const token = registered.json("access_token");
    const me = http.get(`${base}/api/v1/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    const organizationId = me.json("organizations.0.id");
    const app = json(
      "POST",
      `/api/v1/organizations/${organizationId}/applications`,
      { name: "Load test", environment: "test" },
      token,
    );
    if (app.status !== 201) fail(`application failed: ${app.status}`);
    const receiver = json(
      "POST",
      `/api/v1/organizations/${organizationId}/receivers`,
      { label: "Load receiver", provider: "BKASH", phone: `017${String(organization).padStart(8, "0")}` },
      token,
    );
    if (receiver.status !== 201) fail(`receiver failed: ${receiver.status}`);
    const appId = app.json("id");
    const receiverId = receiver.json("id");
    let endpointId = null;
    if (webhookUrl) {
      const endpoint = json(
        "POST",
        `/api/v1/organizations/${organizationId}/applications/${appId}/webhooks`,
        { url: webhookUrl, subscribed_events: ["payment.confirmed"] },
        token,
      );
      if (endpoint.status !== 201) fail(`webhook failed: ${endpoint.status}`);
      endpointId = endpoint.json("id");
    }
    for (let orderNumber = 0; orderNumber < 10; orderNumber += 1) {
      const order = json(
        "POST",
        `/api/v1/organizations/${organizationId}/applications/${appId}/orders`,
        { amount_minor: 50000, payment_reference: `L${organization}-${orderNumber}` },
        token,
        { "Idempotency-Key": `${run}-${organization}-${orderNumber}` },
      );
      if (order.status !== 201) fail(`order failed: ${order.status}`);
      fixtures.push({
        token,
        organizationId,
        appId,
        receiverId,
        endpointId,
        orderId: order.json("id"),
        publicId: order.json("public_id"),
      });
    }
  }
  return fixtures;
}

export function checkoutTraffic(fixtures) {
  const fixture = fixtures[__ITER % fixtures.length];
  const response = http.get(`${base}/api/v1/checkout/${fixture.publicId}`);
  check(response, { "checkout available": (result) => result.status === 200 });
}

export function ingestionBurst(fixtures) {
  const fixture = fixtures[__ITER % fixtures.length];
  const response = json(
    "POST",
    `/api/v1/organizations/${fixture.organizationId}/applications/${fixture.appId}/simulator`,
    {
      order_id: fixture.orderId,
      receiver_id: fixture.receiverId,
      sender: "01812345678",
      scenario: "success",
    },
    fixture.token,
  );
  check(response, { "transaction reconciled": (result) => result.status === 200 });
}

export function webhookDelivery(fixtures) {
  const fixture = fixtures[__ITER % fixtures.length];
  if (!fixture.endpointId) return;
  sleep(1);
  const response = http.get(
    `${base}/api/v1/organizations/${fixture.organizationId}/applications/${fixture.appId}/webhooks/${fixture.endpointId}/deliveries`,
    { headers: { Authorization: `Bearer ${fixture.token}` } },
  );
  check(response, { "webhook delivered": (result) => result.status === 200 && result.json().length > 0 });
}
