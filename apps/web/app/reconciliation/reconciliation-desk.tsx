"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";

type Organization = { id: string; name: string; role: string };
type Case = {
  id: string;
  application_id: string | null;
  transaction_id: string;
  order_id: string | null;
  payment_id: string | null;
  decision: "AUTO_MATCH" | "MANUAL_REVIEW" | "NO_MATCH" | "REJECTED";
  status: "OPEN" | "RESOLVED";
  score: number;
  reason_codes: string[];
  conflicts: string[];
  candidate_order_ids: string[];
  resolution_note: string | null;
};

const label = (value: string) => value.toLowerCase().replaceAll("_", " ");
const short = (value: string | null) => value ? `${value.slice(0, 8)}…${value.slice(-4)}` : "—";

async function json<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const data = await response.json().catch(() => ({ error: { code: "REQUEST_FAILED" } }));
    throw new Error(data.error?.code || "REQUEST_FAILED");
  }
  return response.json() as Promise<T>;
}

export default function ReconciliationDesk() {
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [organization, setOrganization] = useState("");
  const [cases, setCases] = useState<Case[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [filter, setFilter] = useState<"OPEN" | "RESOLVED">("OPEN");
  const [authRequired, setAuthRequired] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [orderId, setOrderId] = useState("");

  const current = cases.find((item) => item.id === selected) || cases[0] || null;
  const counts = useMemo(() => ({
    review: cases.filter((item) => item.decision === "MANUAL_REVIEW").length,
    unmatched: cases.filter((item) => item.decision === "NO_MATCH").length,
    resolved: cases.filter((item) => item.status === "RESOLVED").length,
  }), [cases]);

  async function loadCases(org = organization, status = filter) {
    if (!org) return;
    setLoading(true);
    try {
      const result = await json<Case[]>(await fetch(
        `/api/operator/cases?organization_id=${org}&status=${status}`,
        { cache: "no-store" },
      ));
      setCases(result);
      setSelected(result[0]?.id || null);
      setError("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "REQUEST_FAILED");
    } finally { setLoading(false); }
  }

  async function boot() {
    try {
      const result = await json<Organization[]>(await fetch(
        "/api/operator/organizations", { cache: "no-store" },
      ));
      setOrganizations(result);
      setAuthRequired(false);
      const org = result[0]?.id || "";
      setOrganization(org);
      if (org) await loadCases(org, filter);
      else setLoading(false);
    } catch {
      setAuthRequired(true);
      setLoading(false);
    }
  }

  // The initial load is intentionally run once; later refreshes are explicit user actions.
  // eslint-disable-next-line react-hooks/set-state-in-effect, react-hooks/exhaustive-deps
  useEffect(() => { void boot(); }, []);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const form = new FormData(event.currentTarget);
    try {
      await json(await fetch("/api/operator/session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: form.get("email"), password: form.get("password") }),
      }));
      await boot();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "AUTH_INVALID");
    } finally { setBusy(false); }
  }

  async function act(action: "match" | "unrelated" | "note" | "reverse") {
    if (!current || !organization) return;
    setBusy(true);
    setError("");
    const path = action === "reverse"
      ? `/api/operator/payments/${current.payment_id}/reverse`
      : `/api/operator/cases/${current.id}/${action}`;
    try {
      await json(await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          organization_id: organization,
          ...(action === "match" ? { order_id: orderId } : {}),
          note: note || (action === "unrelated" ? "Marked unrelated by operator" : undefined),
        }),
      }));
      setNote("");
      setOrderId("");
      await loadCases();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "REQUEST_FAILED");
    } finally { setBusy(false); }
  }

  if (authRequired) return <main className="operator-shell sign-in-shell">
    <section className="sign-in-panel" aria-labelledby="sign-in-title">
      <p className="eyebrow">Operations access</p>
      <h1 id="sign-in-title">Reconciliation desk</h1>
      <p className="operator-intro">Sign in with your Trinol Payment account to review payment evidence.</p>
      <form onSubmit={signIn}>
        <label className="field-label" htmlFor="email">Email</label>
        <input className="operator-input" id="email" name="email" type="email" autoComplete="email" required />
        <label className="field-label" htmlFor="password">Password</label>
        <input className="operator-input" id="password" name="password" type="password" autoComplete="current-password" minLength={12} required />
        {error && <p className="operator-error" role="alert">{label(error)}</p>}
        <button className="operator-primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      </form>
    </section>
  </main>;

  return <main className="operator-shell">
    <section className="operator-topline">
      <div>
        <p className="eyebrow">Reconciliation</p>
        <h1>Evidence queue</h1>
        <p className="operator-intro">Resolve ambiguous and unmatched device-observed transactions.</p>
      </div>
      <div className="operator-controls">
        <label htmlFor="organization">Organization</label>
        <select id="organization" value={organization} onChange={(event) => {
          setOrganization(event.target.value); void loadCases(event.target.value, filter);
        }}>
          {organizations.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}
        </select>
        <button className="text-button" onClick={async () => {
          await fetch("/api/operator/session", { method: "DELETE" }); setAuthRequired(true);
        }}>Sign out</button>
      </div>
    </section>

    <section className="queue-metrics" aria-label="Queue summary">
      <div><span>Needs review</span><strong>{counts.review}</strong></div>
      <div><span>Unmatched</span><strong>{counts.unmatched}</strong></div>
      <div><span>Resolved here</span><strong>{counts.resolved}</strong></div>
    </section>

    <section className="reconciliation-workspace">
      <div className="case-list-panel">
        <div className="case-list-heading">
          <h2>Cases</h2>
          <div className="segmented" aria-label="Case status">
            {(["OPEN", "RESOLVED"] as const).map((status) => <button
              className={filter === status ? "active" : ""}
              key={status}
              onClick={() => { setFilter(status); void loadCases(organization, status); }}
            >{label(status)}</button>)}
          </div>
        </div>
        {loading ? <p className="queue-empty">Loading evidence…</p> : cases.length === 0
          ? <p className="queue-empty">No {filter.toLowerCase()} cases.</p>
          : <div className="case-table" role="list">
            {cases.map((item) => <button
              className={`case-row ${current?.id === item.id ? "selected" : ""}`}
              key={item.id}
              onClick={() => { setSelected(item.id); setOrderId(item.order_id || ""); }}
              role="listitem"
            >
              <span className={`status-mark ${item.decision.toLowerCase()}`} aria-hidden="true" />
              <span><strong>{label(item.decision)}</strong><small>{short(item.transaction_id)}</small></span>
              <span className="score">{item.score}</span>
            </button>)}
          </div>}
      </div>

      <aside className="case-inspector" aria-live="polite">
        {!current ? <div className="inspector-empty"><h2>Select a case</h2><p>Evidence and safe actions appear here.</p></div> : <>
          <div className="inspector-heading">
            <div><p className="eyebrow">Case {short(current.id)}</p><h2>{label(current.decision)}</h2></div>
            <span className={`case-state ${current.status.toLowerCase()}`}>{label(current.status)}</span>
          </div>
          <dl className="evidence-grid">
            <div><dt>Transaction</dt><dd>{short(current.transaction_id)}</dd></div>
            <div><dt>Order</dt><dd>{short(current.order_id)}</dd></div>
            <div><dt>Match score</dt><dd>{current.score}/100</dd></div>
            <div><dt>Candidates</dt><dd>{current.candidate_order_ids.length}</dd></div>
          </dl>
          <section className="reason-section"><h3>Why it stopped</h3>
            <div className="reason-list">{current.reason_codes.map((reason) => <span key={reason}>{label(reason)}</span>)}</div>
            {current.conflicts.map((conflict) => <p className="conflict" key={conflict}>{label(conflict)}</p>)}
          </section>
          {current.status === "OPEN" && <section className="resolution-panel"><h3>Resolution</h3>
            <label className="field-label" htmlFor="order-id">Order ID</label>
            <input className="operator-input" id="order-id" value={orderId} onChange={(event) => setOrderId(event.target.value)} placeholder="Paste an eligible order UUID" />
            <label className="field-label" htmlFor="note">Operator note</label>
            <textarea id="note" value={note} onChange={(event) => setNote(event.target.value)} maxLength={500} placeholder="Record the evidence you checked" />
            {error && <p className="operator-error" role="alert">{label(error)}</p>}
            <div className="action-row">
              <button className="operator-primary" disabled={busy || !orderId} onClick={() => void act("match")}>Confirm match</button>
              <button className="operator-secondary" disabled={busy || !note} onClick={() => void act("note")}>Save note</button>
              <button className="operator-danger" disabled={busy} onClick={() => void act("unrelated")}>Mark unrelated</button>
            </div>
          </section>}
          {current.status === "RESOLVED" && current.resolution_note && <section className="reason-section"><h3>Resolution note</h3><p>{current.resolution_note}</p></section>}
          {current.payment_id && current.reason_codes.includes("MANUAL_REVIEW_APPROVED") && <section className="reversal-panel">
            <h3>Incorrect manual match?</h3><p>Reversal preserves history and releases the order if it is still open.</p>
            <textarea value={note} onChange={(event) => setNote(event.target.value)} maxLength={500} placeholder="Required reversal reason" />
            <button className="operator-danger" disabled={busy || !note} onClick={() => void act("reverse")}>Reverse manual match</button>
          </section>}
        </>}
      </aside>
    </section>
  </main>;
}
