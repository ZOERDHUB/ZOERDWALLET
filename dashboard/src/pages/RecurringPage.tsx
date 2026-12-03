import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { apiRequest } from "../api/client";

type Alias = { id: string; handle: string };
type Schedule = {
  id: string; recipient_alias: string; label: string; amount_zatoshis: string;
  frequency: "daily" | "weekly" | "monthly"; next_run_at: string;
  enabled: boolean; requires_approval: boolean;
};
type ScheduleForm = Omit<Schedule, "id" | "requires_approval">;
const empty: ScheduleForm = {
  recipient_alias: "", label: "", amount_zatoshis: "",
  frequency: "monthly", next_run_at: "", enabled: true,
};
const fmt = (v: string) => (Number(v) / 100_000_000).toLocaleString(undefined, { maximumFractionDigits: 8 }) + " ZEC";
const message = (error: unknown) => error instanceof Error ? error.message : "The operation failed.";

export function RecurringPage() {
  const navigate = useNavigate();
  const [aliases, setAliases] = useState<Alias[]>([]);
  const [items, setItems] = useState<Schedule[]>([]);
  const [alias, setAlias] = useState("");
  const [form, setForm] = useState<ScheduleForm>(empty);
  const [editing, setEditing] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  async function refresh() {
    const [a, s] = await Promise.all([
      apiRequest<Alias[]>("/api/v1/aliases/"),
      apiRequest<Schedule[]>("/api/v1/recurring-payments/"),
    ]);
    setAliases(a ?? []);
    setItems(s ?? []);
  }
  useEffect(() => { void refresh().catch(e => setError(message(e))); }, []);
  async function saveAlias(event: FormEvent) {
    event.preventDefault(); setPending(true); setError(""); setNotice("");
    try {
      await apiRequest("/api/v1/aliases/", { method: "POST", body: JSON.stringify({ handle: alias }) });
      setAlias(""); await refresh(); setNotice("Alias created and ready to share.");
    } catch(e) { setError(message(e)); } finally { setPending(false); }
  }
  async function saveSchedule(event: FormEvent) {
    event.preventDefault(); setPending(true); setError(""); setNotice("");
    try {
      const payload = { ...form, next_run_at: new Date(form.next_run_at).toISOString() };
      await apiRequest(
        editing ? `/api/v1/recurring-payments/${encodeURIComponent(editing)}/` : "/api/v1/recurring-payments/",
        { method: editing ? "PUT" : "POST", body: JSON.stringify(payload) },
      );
      setForm(empty); setEditing(null); await refresh();
      setNotice("Schedule saved. Payments require your approval; no ZEC was sent.");
    } catch(e) { setError(message(e)); } finally { setPending(false); }
  }
  async function preparePayment(item: Schedule) {
    if (!window.confirm(`Prepare a fresh 30-minute ZEC receiving address for @${item.recipient_alias}? You will review and approve the transfer separately.`)) return;
    setPending(true); setError(""); setNotice("");
    try {
      const key = typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : undefined;
      if (!key) throw new Error("Secure request IDs are unavailable in this browser.");
      const response = await apiRequest<{address: string; amount_zatoshis: string}>("/api/v1/aliases/pay/", {
        method: "POST",
        headers: { "Idempotency-Key": key },
        body: JSON.stringify({ recipient_alias: item.recipient_alias, amount_zatoshis: item.amount_zatoshis }),
      });
      if (!response?.address) throw new Error("Unable to allocate a receiving address.");
      navigate(`/send?recipient=${encodeURIComponent(response.address)}&zats=${encodeURIComponent(response.amount_zatoshis)}`);
    } catch (e) { setError(message(e)); } finally { setPending(false); }
  }
  async function change(item: Schedule, enabled?: boolean, remove = false) {
    setPending(true); setError(""); setNotice("");
    try {
      const path = `/api/v1/recurring-payments/${encodeURIComponent(item.id)}/`;
      await apiRequest(path, remove ? { method: "DELETE" } : {
        method: "PUT", body: JSON.stringify({ ...item, enabled }),
      });
      await refresh();
      setNotice(remove ? "Schedule deleted." : "Schedule updated.");
    } catch(e) { setError(message(e)); } finally { setPending(false); }
  }
  function edit(item: Schedule) {
    setEditing(item.id);
    setForm({
      label: item.label, recipient_alias: item.recipient_alias,
      amount_zatoshis: item.amount_zatoshis, frequency: item.frequency,
      next_run_at: item.next_run_at.slice(0, 16), enabled: item.enabled,
    });
  }
  return <section className="payments-page" aria-labelledby="recurring-title">
    <div className="dashboard-heading"><div><p className="eyebrow">ZOERDWALLET Merchant</p><h1 id="recurring-title">Aliases & recurring payments</h1></div></div>
    <p className="audit-note">Recurring schedules are reminders and approval records. No automatic sends are enabled. Recipients must generate a fresh receiving request when payment is due.</p>
    {error && <p role="alert" className="form-error">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    <section className="payment-create-panel">
      <h2>Your wallet aliases</h2>
      <p>Share an alias instead of sharing your login secret or wallet credentials. Aliases never authorize spending.</p>
      {aliases.length ? <ul>{aliases.map(a => <li key={a.id}><strong>@{a.handle}</strong> <button type="button" onClick={() => void navigator.clipboard.writeText("@" + a.handle)}>Copy alias</button></li>)}</ul> : <p>No aliases created yet.</p>}
      <form className="payment-form" onSubmit={saveAlias}>
        <label htmlFor="wallet-alias">New alias</label>
        <input id="wallet-alias" value={alias} onChange={e => setAlias(e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, ""))} minLength={3} maxLength={32} placeholder="jane_payments" required/>
        <button disabled={pending} type="submit">Create alias</button>
      </form>
    </section>
    <section className="payment-create-panel">
      <h2>{editing ? "Edit recurring schedule" : "New recurring schedule"}</h2>
      <form className="payment-form" onSubmit={saveSchedule}>
        <label htmlFor="rec-label">Personal label</label>
        <input id="rec-label" required maxLength={80} value={form.label} placeholder="Jane / monthly rent" onChange={e => setForm({...form, label: e.target.value})}/>
        <label htmlFor="rec-alias">Recipient alias</label>
        <input id="rec-alias" required value={form.recipient_alias} placeholder="jane_payments" onChange={e => setForm({...form, recipient_alias: e.target.value})}/>
        <label htmlFor="rec-amount">Amount (zatoshis, 100,000,000 = 1 ZEC)</label>
        <input id="rec-amount" inputMode="numeric" pattern="[1-9][0-9]*" required value={form.amount_zatoshis} onChange={e => setForm({...form, amount_zatoshis: e.target.value})}/>
        <label htmlFor="rec-frequency">Frequency</label>
        <select id="rec-frequency" value={form.frequency} onChange={e => setForm({...form, frequency: e.target.value as ScheduleForm["frequency"]})}>
          <option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option>
        </select>
        <label htmlFor="rec-next">Next due date and time (your local time)</label>
        <input id="rec-next" type="datetime-local" required value={form.next_run_at} onChange={e => setForm({...form, next_run_at: e.target.value})}/>
        <label className="recurring-enabled-toggle" htmlFor="recurring-enabled"><input id="recurring-enabled" type="checkbox" checked={form.enabled} onChange={e => setForm({...form, enabled: e.target.checked})}/> <span>Enable this schedule</span></label>
        <p className="field-hint">When enabled, this schedule stays active for your reminders and payment preparation. Sending ZEC always requires your approval.</p>
        <button disabled={pending} type="submit">{editing ? "Save changes" : "Save schedule"}</button>
        {editing && <button type="button" onClick={() => { setEditing(null); setForm(empty); }}>Cancel editing</button>}
      </form>
    </section>
    <section className="payment-list-panel">
      <h2>Saved schedules</h2>
      {!items.length && <p>No recurring schedules yet.</p>}
      <ul className="payment-summary">{items.map(item => <li key={item.id} className="payment-card">
        <h3>{item.label}</h3>
        <p>@{item.recipient_alias} · {fmt(item.amount_zatoshis)} · {item.frequency}</p>
        <p>Next due: {new Date(item.next_run_at).toLocaleString()} · {item.enabled ? "Enabled" : "Paused"}</p>
        <p>Approval required before sending.</p>
        <div className="send-actions">
          <button disabled={pending} type="button" onClick={() => void preparePayment(item)}>Prepare payment</button>
          <button disabled={pending} type="button" onClick={() => edit(item)}>Edit</button>
          <button disabled={pending} type="button" onClick={() => void change(item, !item.enabled)}>{item.enabled ? "Pause" : "Resume"}</button>
          <button disabled={pending} type="button" onClick={() => { if (window.confirm("Delete this schedule?")) void change(item, undefined, true); }}>Delete</button>
        </div>
      </li>)}</ul>
    </section>
  </section>;
}
