"use client";

import { FormEvent, useState } from "react";

type CreatedOrder = { id: string; checkout_url: string };

export default function Home() {
  const [order, setOrder] = useState<CreatedOrder | null>(null);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError("");
    const form = new FormData(event.currentTarget);
    const response = await fetch("/api/orders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ amount_minor: Number(form.get("amount_minor")) }),
    });
    const body = await response.json();
    if (response.ok) setOrder(body);
    else setError(body.error ?? "Could not create the order");
    setPending(false);
  }

  return (
    <main>
      <p className="eyebrow">Merchant integration example</p>
      <h1>Create a secure test payment</h1>
      <p className="lede">
        The browser sends only the amount to this merchant server. Your PayFlux API key remains in
        the server route.
      </p>
      <form onSubmit={submit}>
        <label htmlFor="amount">Amount in poisha</label>
        <input id="amount" name="amount_minor" type="number" min="1" defaultValue="50000" required />
        <button disabled={pending}>{pending ? "Creating…" : "Create payment link"}</button>
      </form>
      {error && <p role="alert" className="error">{error}</p>}
      {order && (
        <section aria-live="polite">
          <span>Order {order.id}</span>
          <a href={order.checkout_url}>Open hosted checkout</a>
        </section>
      )}
    </main>
  );
}
