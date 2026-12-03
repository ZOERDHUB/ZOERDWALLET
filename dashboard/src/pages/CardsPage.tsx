import { useEffect, useState, type FormEvent } from "react";
import { apiRequest } from "../api/client";
type Card = {
  id: string; alias: string; status: string; pin_configured: boolean;
  payments_enabled: boolean; provisioning_reference?: string;
};
export function CardsPage() {
  const [cards, setCards] = useState<Card[]>([]);
  const [alias, setAlias] = useState("");
  const [secret, setSecret] = useState("");
  const [reference, setReference] = useState("");
  const [pendingCard, setPendingCard] = useState<string | null>(null);
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const load = async () => setCards(await apiRequest<Card[]>("/api/v1/cards/") ?? []);
  useEffect(() => { void load().catch(e => setError(e instanceof Error ? e.message : "Unable to load cards.")); }, []);
  async function create(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    try {
      const card = await apiRequest<Card>("/api/v1/cards/", { method: "POST", body: JSON.stringify({ alias, login_key: secret }) });
      if (!card?.provisioning_reference) throw new Error("No card identifier returned.");
      setReference(card.provisioning_reference); setPendingCard(card.id);
      setAlias(""); setPin(""); await load();
      setNotice("Card identification reference generated. Save or encode it securely before activation.");
    } catch(e) { setError(e instanceof Error ? e.message : "Unable to provision card."); }
    finally { setBusy(false); }
  }
  async function activate(event: FormEvent) {
    event.preventDefault(); if (!pendingCard) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await apiRequest(`/api/v1/cards/${encodeURIComponent(pendingCard)}/activate/`, {
        method: "POST", body: JSON.stringify({ provisioning_reference: reference, login_key: secret, pin }),
      });
      setReference(""); setPendingCard(null); setPin(""); setSecret("");
      await load(); setNotice("Card activated for identification only. Spending is disabled.");
    } catch(e) { setError(e instanceof Error ? e.message : "Unable to activate card."); }
    finally { setBusy(false); }
  }
  async function revoke(card: Card) {
    if (!window.confirm(`Revoke ${card.alias}? This cannot be undone.`)) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await apiRequest(`/api/v1/cards/${encodeURIComponent(card.id)}/revoke/`, {
        method: "POST", body: JSON.stringify({ login_key: secret }),
      });
      await load(); setNotice("Card revoked.");
    } catch(e) { setError(e instanceof Error ? e.message : "Unable to revoke card."); }
    finally { setBusy(false); }
  }
  return <section className="payments-page">
    <div className="dashboard-heading"><div><p className="eyebrow">ZOERDWALLET Merchant</p><h1>NFC cards</h1></div></div>
    <p className="audit-note">Cards identify your account only. Card payment authorization and automatic debits are disabled. Never put your login secret or wallet seed on a card.</p>
    {error && <p role="alert" className="form-error">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    <section className="payment-create-panel">
      <h2>Provision a card</h2>
      <form className="payment-form" onSubmit={create}>
        <label htmlFor="card-label">Card label</label>
        <input id="card-label" maxLength={80} required value={alias} onChange={e=>setAlias(e.target.value)} placeholder="My office card" />
        <label htmlFor="card-secret">Merchant login secret (required for card actions)</label>
        <input id="card-secret" type="password" required autoComplete="off" value={secret} onChange={e=>setSecret(e.target.value)}/>
        <button disabled={busy} type="submit">Generate card identification reference</button>
      </form>
    </section>
    {reference && pendingCard ? <section className="payment-create-panel">
      <h2>One-time card reference</h2>
      <p>Write this reference to compatible NFC hardware using a trusted reader. It will not be displayed again.</p>
      <textarea className="secret-value" readOnly rows={3} value={reference}/>
      <button type="button" onClick={()=>void navigator.clipboard.writeText(reference)}>Copy reference</button>
      <form className="payment-form" onSubmit={activate}>
        <label htmlFor="card-pin">Create a 6–12 digit card PIN</label>
        <input id="card-pin" type="password" inputMode="numeric" pattern="[0-9]{6,12}" minLength={6} maxLength={12} required value={pin} onChange={e=>setPin(e.target.value)}/>
        <button type="submit" disabled={busy}>Activate identification card</button>
      </form>
    </section> : null}
    <section className="payment-list-panel">
      <h2>Your cards</h2>
      {!cards.length && <p>No cards registered.</p>}
      <ul>{cards.map(card=><li key={card.id} className="payment-card">
        <strong>{card.alias}</strong> · {card.status}
        <p>{card.payments_enabled ? "Payments enabled" : "Payments disabled"} · PIN {card.pin_configured ? "configured" : "not set"}</p>
        {card.status !== "revoked" && <button type="button" disabled={busy || !secret} onClick={()=>void revoke(card)}>Revoke card</button>}
      </li>)}</ul>
    </section>
  </section>;
}
