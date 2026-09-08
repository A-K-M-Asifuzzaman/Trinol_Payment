"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";

type CheckoutData = {
  merchant_name: string; amount_minor: number; currency: string; status: string;
  expires_at: string; server_time: string; environment: "test" | "live"; reference: string | null;
  preferred_provider: string | null; available_providers: string[]; sender_submitted: boolean;
  receiving_available: boolean; receiver: { provider: string; phone: string; account_type: string } | null;
};
const providers = { BKASH: "bKash", NAGAD: "Nagad", ROCKET: "Rocket", UPAY: "Upay" };
const terminal = new Set(["CONFIRMED", "CANCELLED", "EXPIRED", "FAILED"]);
const errors: Record<string, string> = {
  NO_HEALTHY_RECEIVER: "No receiving account is available right now. Please try again shortly.",
  CHECKOUT_ALREADY_STARTED: "Sending details are already set for this order. Contact your merchant to change them.",
  ORDER_UNAVAILABLE: "This payment link is no longer available.",
  INVALID_PROVIDER: "Choose the provider requested for this order.",
  VALIDATION_ERROR: "Enter a valid Bangladesh mobile number.",
  RATE_LIMITED: "Too many requests. Please wait a minute and try again.",
};

export default function Checkout({ publicId }: { publicId: string }) {
  const [data, setData] = useState<CheckoutData | null>(null);
  const [provider, setProvider] = useState("");
  const [sender, setSender] = useState("");
  const [error, setError] = useState("");
  const [loadingError, setLoadingError] = useState("");
  const [busy, setBusy] = useState(false);
  const [remaining, setRemaining] = useState<number | null>(null);
  const [copied, setCopied] = useState(false);
  const base = `/api/checkout/${publicId}`;

  const refresh = useCallback(async () => {
    try {
      const response = await fetch(base, { cache: "no-store" });
      if (!response.ok) throw new Error(response.status === 404 ? "This payment link could not be found." : response.status === 403 ? "Live checkout is not available yet." : "Checkout is temporarily unavailable. Please try again.");
      const next: CheckoutData = await response.json();
      setData(next);
      setProvider(current => current || next.preferred_provider || next.available_providers[0] || "");
      setLoadingError("");
    } catch (cause) { setLoadingError(cause instanceof Error ? cause.message : "Unable to load checkout."); }
  }, [base]);

  useEffect(() => {
    let disposed = false;
    const update = () => { if (!disposed) void refresh(); };
    update();
    const source = new EventSource(`${base}/events`);
    const polling = window.setInterval(update, 10000);
    source.addEventListener("status", (event: MessageEvent) => {
      update();
      try {
        if (terminal.has(JSON.parse(event.data).status)) {
          source.close(); window.clearInterval(polling);
        }
      } catch { /* Polling remains available if an event is malformed. */ }
    });
    return () => { disposed = true; source.close(); window.clearInterval(polling); };
  }, [base, refresh]);

  useEffect(() => {
    if (!data) return;
    const baseline = Math.max(0, new Date(data.expires_at).getTime() - new Date(data.server_time).getTime());
    const started = performance.now();
    const tick = () => setRemaining(Math.max(0, Math.ceil((baseline - (performance.now() - started)) / 1000)));
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [data]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const session = await fetch(`${base}/sessions`, { method: "POST" });
      if (!session.ok) throw new Error("Unable to start checkout. Please refresh and try again.");
      const response = await fetch(`${base}/sender`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ provider, sender }) });
      const body = await response.json();
      if (!response.ok) throw new Error(errors[body.error?.code] || "Unable to continue. Please try again.");
      setSender(""); setData(body);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to continue."); }
    finally { setBusy(false); }
  }

  if (!data) return <main className="state-page" aria-live="polite"><h1>{loadingError || "Loading your payment…"}</h1>
    {loadingError && <button className="secondary" onClick={() => void refresh()}>Try again</button>}</main>;
  const status = !terminal.has(data.status) && remaining === 0 ? "EXPIRED" : data.status;
  const amount = `${Math.floor(data.amount_minor / 100).toLocaleString("en-BD")}.${String(data.amount_minor % 100).padStart(2, "0")}`;
  const blocked = terminal.has(status);

  return <main className="checkout">
    <aside className="summary" aria-label="Order summary">
      <p className="label">Pay to</p><h2>{data.merchant_name}</h2>
      <p className="label">Total amount</p><p className="amount">৳{amount}</p><p className="label">BDT</p><hr />
      <div className="summary-details"><div><p className="label">Order</p><p className="order-reference">{data.reference || publicId.slice(0, 8).toUpperCase()}</p></div>
      <div><p className="label timer-label">Expires in</p><p className="timer" role="timer">{remaining === null ? "—:—" : `${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, "0")}`}</p></div></div>
      {data.environment === "test" && <div className="test-notice"><span className="info-icon" aria-hidden="true">i</span><div><strong>Test payment</strong><p>Use test details. No real money is required.</p></div></div>}
    </aside>
    <section className="payment-form" aria-label="Payment details">
      <h1>{status === "CONFIRMED" ? "Payment confirmed" : status === "EXPIRED" ? "Payment link expired" : status === "CANCELLED" ? "Payment cancelled" : status === "FAILED" ? "Payment unavailable" : data.sender_submitted ? "Waiting for your payment" : "Complete your payment"}</h1>
      {blocked ? <p className="intro" role="status">{status === "CONFIRMED" ? "Your merchant has received the payment confirmation." : "Contact your merchant for a new payment link."}</p> : <>
        {!data.sender_submitted ? <><p className="intro">Choose a provider and enter the number you will send from.</p>
          <form onSubmit={submit}>
            <fieldset disabled={busy}><legend className="sr-only">Payment provider</legend><div className="provider-grid">
              {Object.entries(providers).map(([value, label]) => <label className="provider" key={value}><input className="sr-only" type="radio" name="provider" value={value} checked={provider === value} disabled={!data.available_providers.includes(value) || !!data.preferred_provider && data.preferred_provider !== value} onChange={() => setProvider(value)} required />{label}</label>)}
            </div></fieldset>
            <label className="input-label" htmlFor="sender">Your sending number</label>
            <input id="sender" className="phone-input" type="tel" inputMode="tel" autoComplete="tel" placeholder="01XXXXXXXXX" maxLength={32} required value={sender} onChange={event => setSender(event.target.value)} aria-describedby="sender-hint" disabled={busy} />
            <p id="sender-hint" className="hint">Use the mobile number linked to your MFS account.</p>
            {!data.receiving_available && <p className="notice" role="status">No receiving account is available right now. Please check again shortly.</p>}
            {error && <p className="error" role="alert">{error}</p>}
            <button className="primary" disabled={busy || !provider || !data.receiving_available || !!loadingError}>{busy ? "Starting checkout…" : "Continue"}</button>
          </form></> : <>
          <p className="intro">{data.environment === "test" ? "Use the device simulator for this test payment. Do not send real money." : "Send the exact amount to the personal account below. Keep this page open for confirmation."}</p>
          {data.receiver && !loadingError ? <div className="receiver"><p className="label">{providers[data.receiver.provider as keyof typeof providers]} · Personal account</p><p className="receiver-number">{data.receiver.phone.replace(/^880/, "0")}</p>
            <button className="secondary" onClick={async () => { try { await navigator.clipboard.writeText(data.receiver!.phone.replace(/^880/, "0")); setCopied(true); } catch { setError("Select and copy the receiving number manually."); } }}>{copied ? "Copied" : "Copy number"}</button></div> : <p className="notice">The receiving device is offline. Do not send money until it reconnects. Contact your merchant if you already sent it.</p>}
          <p className="status-line" role="status">{status === "MANUAL_REVIEW" ? "Your payment needs merchant review." : "Waiting for transaction confirmation…"}</p>
          {error && <p className="error" role="alert">{error}</p>}
        </>}
        <div className="steps"><ol><li>Choose your account</li><li>Send the exact amount</li><li>Wait for confirmation</li></ol></div>
      </>}
      {loadingError && <p className="error" role="alert">Connection interrupted. Reconnecting automatically.</p>}
    </section>
  </main>;
}
