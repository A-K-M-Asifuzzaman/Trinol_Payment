"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";

type Organization = { id: string; name: string; role: string };
type Transaction = {
  id: string; provider: string; amount_minor: number; sender_masked: string;
  status: string; detected_at: string;
};
type Device = {
  id: string; label: string; model: string; status: string; last_seen_at: string | null;
  online: boolean; queue_depth: number; parser_version: string | null;
};
type Overview = {
  environment: "test" | "live";
  confirmed_amount_minor: number; confirmed_payments: number; pending_orders: number;
  review_cases: number; unmatched_amount_minor: number;
  provider_split: { provider: string; amount_minor: number; count: number }[];
  daily_volume: { date: string; amount_minor: number }[];
  recent_transactions: Transaction[]; devices: Device[];
  webhooks: { succeeded: number; failed: number };
  latest_payment: null | {
    id: string; provider: string; amount_minor: number; status: string;
    stages: { stage: string; at: string }[];
  };
};

const nav = ["Overview", "Orders", "Payments", "Transactions", "Reconciliation", "Payment Links", "Receiver Accounts", "Devices", "Analytics", "Developers", "Team", "Settings"];
const money = (minor: number) => `৳${(minor / 100).toLocaleString("en-BD", { minimumFractionDigits: 2 })}`;
const label = (value: string) => value.toLowerCase().replaceAll("_", " ");

async function json<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const data = await response.json().catch(() => ({ error: { code: "REQUEST_FAILED" } }));
    throw new Error(data.error?.code || "REQUEST_FAILED");
  }
  return response.json() as Promise<T>;
}

export default function Dashboard() {
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [organization, setOrganization] = useState("");
  const [environment, setEnvironment] = useState<"test" | "live">("test");
  const [data, setData] = useState<Overview | null>(null);
  const [authRequired, setAuthRequired] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const maxVolume = useMemo(() => Math.max(1, ...(data?.daily_volume.map((day) => day.amount_minor) || [])), [data]);

  async function load(org = organization, env = environment) {
    if (!org) return;
    setLoading(true);
    try {
      setData(await json<Overview>(await fetch(
        `/api/operator/dashboard?organization_id=${org}&environment=${env}`,
        { cache: "no-store" },
      )));
      setError("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "REQUEST_FAILED");
    } finally { setLoading(false); }
  }

  async function boot() {
    try {
      const result = await json<Organization[]>(await fetch("/api/operator/organizations", { cache: "no-store" }));
      setOrganizations(result);
      setAuthRequired(false);
      const org = result[0]?.id || "";
      setOrganization(org);
      if (org) await load(org, environment); else setLoading(false);
    } catch { setAuthRequired(true); setLoading(false); }
  }

  // Initial session discovery runs once; controls trigger later refreshes.
  // eslint-disable-next-line react-hooks/set-state-in-effect, react-hooks/exhaustive-deps
  useEffect(() => { void boot(); }, []);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setLoading(true); setError("");
    const form = new FormData(event.currentTarget);
    try {
      await json(await fetch("/api/operator/session", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: form.get("email"), password: form.get("password") }),
      }));
      await boot();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "AUTH_INVALID"); setLoading(false);
    }
  }

  if (authRequired) return <main className="dashboard-shell dashboard-login">
    <section className="sign-in-panel" aria-labelledby="dashboard-login-title">
      <p className="eyebrow">Operations access</p><h1 id="dashboard-login-title">Payment overview</h1>
      <p className="operator-intro">Sign in to view your organization&apos;s payment operations.</p>
      <form onSubmit={signIn}>
        <label className="field-label" htmlFor="dashboard-email">Email</label>
        <input className="operator-input" id="dashboard-email" name="email" type="email" autoComplete="email" required />
        <label className="field-label" htmlFor="dashboard-password">Password</label>
        <input className="operator-input" id="dashboard-password" name="password" type="password" autoComplete="current-password" minLength={12} required />
        {error && <p className="operator-error" role="alert">{label(error)}</p>}
        <button className="operator-primary" disabled={loading}>{loading ? "Signing in…" : "Sign in"}</button>
      </form>
    </section>
  </main>;

  const webhookTotal = (data?.webhooks.succeeded || 0) + (data?.webhooks.failed || 0);
  const webhookRate = webhookTotal ? Math.round((data!.webhooks.succeeded / webhookTotal) * 100) : 100;
  return <main className="dashboard-shell">
    <aside className="dashboard-nav">
      <a className="dashboard-brand" href="/dashboard"><span>TP</span>Trinol Payment</a>
      <nav aria-label="Operations">
        {nav.map((item) => item === "Overview" || item === "Reconciliation"
          ? <a key={item} className={item === "Overview" ? "active" : ""}
            href={item === "Overview" ? "/dashboard" : "/reconciliation"}>{item}</a>
          : <span key={item} aria-disabled="true">{item}</span>)}
      </nav>
    </aside>
    <section className="dashboard-main">
      <header className="dashboard-topbar">
        <div><p className="eyebrow">Operations overview</p><h1>Money movement, at a glance.</h1></div>
        <div className="dashboard-filters">
          <select aria-label="Organization" value={organization} onChange={(event) => { setOrganization(event.target.value); void load(event.target.value, environment); }}>
            {organizations.map((org) => <option key={org.id} value={org.id}>{org.name}</option>)}
          </select>
          <div className="environment-switch" aria-label="Environment">
            {(["test", "live"] as const).map((env) => <button className={environment === env ? "active" : ""} key={env} onClick={() => { setEnvironment(env); void load(organization, env); }}>{env}</button>)}
          </div>
          <button className="text-button" onClick={async () => { await fetch("/api/operator/session", { method: "DELETE" }); setAuthRequired(true); }}>Sign out</button>
        </div>
      </header>
      {error && <p className="dashboard-alert" role="alert">{label(error)}</p>}
      {loading || !data ? <p className="dashboard-loading">Loading operations…</p> : <>
        <section className="dashboard-stats" aria-label="Payment summary">
          <article><span>Confirmed volume</span><strong>{money(data.confirmed_amount_minor)}</strong><small>{data.confirmed_payments} payments</small></article>
          <article><span>Pending orders</span><strong>{data.pending_orders}</strong><small>Still eligible</small></article>
          <article><span>Needs review</span><strong>{data.review_cases}</strong><small><a href="/reconciliation">Open queue</a></small></article>
          <article><span>Unmatched value</span><strong>{money(data.unmatched_amount_minor)}</strong><small>Preserved evidence</small></article>
        </section>
        <section className="dashboard-grid">
          <article className="dashboard-card volume-card"><div className="card-heading"><div><p className="eyebrow">Seven days</p><h2>Confirmed volume</h2></div><strong>{money(data.confirmed_amount_minor)}</strong></div>
            <div className="volume-chart" aria-label="Daily confirmed payment volume">
              {data.daily_volume.map((day) => <div key={day.date} className="volume-day"><span style={{ height: `${Math.max(3, day.amount_minor / maxVolume * 100)}%` }} title={money(day.amount_minor)} /><small>{new Date(`${day.date}T00:00:00Z`).toLocaleDateString("en", { weekday: "short", timeZone: "UTC" })}</small></div>)}
            </div>
          </article>
          <article className="dashboard-card provider-card"><div className="card-heading"><div><p className="eyebrow">Distribution</p><h2>Providers</h2></div></div>
            {data.provider_split.length ? data.provider_split.map((provider) => <div className="provider-line" key={provider.provider}><div><strong>{provider.provider}</strong><span>{provider.count} payments</span></div><b>{money(provider.amount_minor)}</b></div>) : <p className="card-empty">No confirmed payments yet.</p>}
            <div className="health-line"><span>Webhook delivery</span><strong>{webhookRate}%</strong><small>{data.webhooks.failed} failed attempts</small></div>
          </article>
          <article className="dashboard-card timeline-card"><div className="card-heading"><div><p className="eyebrow">Latest canonical payment</p><h2>Payment timeline</h2></div>{data.latest_payment && <strong>{money(data.latest_payment.amount_minor)} · {data.latest_payment.provider}</strong>}</div>
            {data.latest_payment ? <ol className="payment-timeline">{data.latest_payment.stages.map((stage, index) => <li key={`${stage.stage}-${stage.at}`} className={index === data.latest_payment!.stages.length - 1 ? "current" : ""}><span>{index + 1}</span><div><strong>{stage.stage}</strong><small>{new Date(stage.at).toLocaleString("en-BD", { dateStyle: "medium", timeStyle: "short" })}</small></div></li>)}</ol> : <p className="card-empty">The first confirmed payment will appear here.</p>}
          </article>
          <article className="dashboard-card transactions-card"><div className="card-heading"><div><p className="eyebrow">Latest evidence</p><h2>Recent transactions</h2></div></div>
            <div className="dashboard-table">{data.recent_transactions.length ? data.recent_transactions.map((transaction) => <div key={transaction.id}><span className={`status-mark ${transaction.status.toLowerCase()}`} /><span><strong>{transaction.provider}</strong><small>{transaction.sender_masked} · {label(transaction.status)}</small></span><b>{money(transaction.amount_minor)}</b></div>) : <p className="card-empty">No transactions in this environment.</p>}</div>
          </article>
          <article className="dashboard-card devices-card"><div className="card-heading"><div><p className="eyebrow">Bridge health</p><h2>Devices</h2></div><strong>{data.devices.filter((device) => device.online).length}/{data.devices.length} online</strong></div>
            <div className="dashboard-table">{data.devices.length ? data.devices.map((device) => <div key={device.id}><span className={`health-dot ${device.online ? "online" : "offline"}`} /><span><strong>{device.label}</strong><small>{device.model} · queue {device.queue_depth}</small></span><b>{device.online ? "Ready" : "Offline"}</b></div>) : <p className="card-empty">No paired devices.</p>}</div>
          </article>
        </section>
      </>}
    </section>
  </main>;
}
