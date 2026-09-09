import { createHmac, timingSafeEqual } from "node:crypto";

export interface OrderInput {
  amount_minor: number;
  description?: string;
  reference?: string;
  payment_reference?: string;
  preferred_provider?: "BKASH" | "NAGAD" | "ROCKET" | "UPAY";
  expires_in_seconds?: number;
  metadata?: Record<string, unknown>;
}

export interface Order extends OrderInput {
  id: string;
  public_id: string;
  application_id: string;
  currency: "BDT";
  status: string;
  checkout_url: string;
  created_at: string;
  expires_at: string;
}

export interface Transaction {
  id: string;
  receiver_id: string;
  environment: "test" | "live";
  provider: string;
  amount_minor: number;
  currency: "BDT";
  sender_masked: string;
  provider_transaction_id: string | null;
  payment_reference: string | null;
  occurred_at: string;
  detected_at: string;
  source: string;
  status: string;
  reason_codes: string[];
}

export interface Payment {
  id: string;
  transaction_id: string;
  order_id: string | null;
  amount_minor: number;
  currency: "BDT";
  provider: string;
  status: "CONFIRMED" | "REVERSED";
  confirmed_at: string;
}

export interface Verification {
  reservation_id: string;
  reservation_token: string;
  expires_at: string;
  transaction: Transaction;
}

export interface WebhookEndpoint {
  id: string;
  url: string;
  subscribed_events: string[];
  enabled: boolean;
  created_at: string;
  rotated_at: string | null;
  secret?: string;
}

export interface WebhookEvent {
  event_id: string;
  event_type: string;
  [key: string]: unknown;
}

export class PayFluxError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    public readonly requestId?: string,
  ) {
    super(code);
    this.name = "PayFluxError";
  }
}

export class PayFluxClient {
  private readonly baseUrl: string;

  constructor(
    private readonly apiKey: string,
    baseUrl = "http://localhost:8000",
    private readonly fetcher: typeof fetch = fetch,
  ) {
    if (!apiKey.startsWith("pf_test_") && !apiKey.startsWith("pf_live_")) {
      throw new Error("A server-side PayFlux API key is required");
    }
    this.baseUrl = baseUrl.replace(/\/$/, "");
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const response = await this.fetcher(`${this.baseUrl}${path}`, {
      ...init,
      headers: {
        Authorization: `Bearer ${this.apiKey}`,
        "Content-Type": "application/json",
        ...init.headers,
      },
    });
    const body = (await response.json()) as T | {
      error?: { code?: string; request_id?: string };
    };
    if (!response.ok) {
      const failure = body as { error?: { code?: string; request_id?: string } };
      throw new PayFluxError(
        response.status,
        failure.error?.code ?? "API_ERROR",
        failure.error?.request_id,
      );
    }
    return body as T;
  }

  createOrder(input: OrderInput, idempotencyKey: string): Promise<Order> {
    return this.request("/api/v1/orders", {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify(input),
    });
  }

  listOrders(): Promise<Order[]> {
    return this.request("/api/v1/orders");
  }

  getOrder(id: string): Promise<Order> {
    return this.request(`/api/v1/orders/${encodeURIComponent(id)}`);
  }

  listPayments(): Promise<Payment[]> {
    return this.request("/api/v1/payments");
  }

  getPayment(id: string): Promise<Payment> {
    return this.request(`/api/v1/payments/${encodeURIComponent(id)}`);
  }

  listTransactions(): Promise<Transaction[]> {
    return this.request("/api/v1/transactions");
  }

  getTransaction(id: string): Promise<Transaction> {
    return this.request(`/api/v1/transactions/${encodeURIComponent(id)}`);
  }

  verifyTransaction(input: Record<string, unknown>): Promise<Verification> {
    return this.request("/api/v1/transactions/verify", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  confirmTransaction(input: Record<string, unknown>): Promise<Payment> {
    return this.request("/api/v1/transactions/confirm", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  createWebhook(url: string, subscribedEvents: string[]): Promise<WebhookEndpoint> {
    return this.request("/api/v1/webhooks", {
      method: "POST",
      body: JSON.stringify({ url, subscribed_events: subscribedEvents }),
    });
  }

  listWebhooks(): Promise<WebhookEndpoint[]> {
    return this.request("/api/v1/webhooks");
  }
}

type WebhookHeaders = Headers | Record<string, string | string[] | undefined>;

function getHeader(headers: WebhookHeaders, name: string): string | null {
  if (headers instanceof Headers) return headers.get(name);
  const found = Object.entries(headers).find(([key]) => key.toLowerCase() === name.toLowerCase());
  const value = found?.[1];
  return Array.isArray(value) ? (value[0] ?? null) : (value ?? null);
}

export function verifyWebhook(
  rawBody: string | Uint8Array,
  headers: WebhookHeaders,
  secret: string,
  toleranceSeconds = 300,
  currentTimeSeconds = Math.floor(Date.now() / 1000),
): WebhookEvent {
  const timestamp = getHeader(headers, "PayFlux-Timestamp");
  const supplied = getHeader(headers, "PayFlux-Signature");
  if (!timestamp || !/^\d+$/.test(timestamp) || !supplied?.startsWith("v1=")) {
    throw new Error("Invalid PayFlux webhook headers");
  }
  const stamp = Number(timestamp);
  if (Math.abs(currentTimeSeconds - stamp) > toleranceSeconds) {
    throw new Error("Stale PayFlux webhook");
  }
  const body = typeof rawBody === "string" ? Buffer.from(rawBody) : Buffer.from(rawBody);
  const expected = createHmac("sha256", secret)
    .update(Buffer.concat([Buffer.from(`${timestamp}.`), body]))
    .digest();
  const signature = supplied.slice(3);
  if (!/^[a-f0-9]{64}$/i.test(signature)) throw new Error("Invalid PayFlux signature");
  const actual = Buffer.from(signature, "hex");
  if (!timingSafeEqual(actual, expected)) throw new Error("Invalid PayFlux signature");
  return JSON.parse(body.toString("utf8")) as WebhookEvent;
}
