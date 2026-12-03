import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { apiRequest } from "../api/client";

const ZAT = 100_000_000n;
const LIMIT = 2_100_000_000_000_000n;
function toZatoshis(input: string): string | null {
  if (!/^(?:0|[1-9][0-9]*)(?:\.[0-9]{1,8})?$/.test(input.trim())) return null;
  try {
    const [whole, fraction = ""] = input.trim().split(".");
    const value = BigInt(whole) * ZAT + BigInt((fraction + "00000000").slice(0, 8));
    return value > 0n && value <= LIMIT ? value.toString() : null;
  } catch { return null; }
}

export function AliasTransferPage() {
  const navigate = useNavigate();
  const [recipient, setRecipient] = useState("");
  const [amount, setAmount] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent) {
    event.preventDefault();
    const zats = toZatoshis(amount);
    if (!zats) { setError("Enter a positive ZEC amount with at most eight decimal places."); return; }
    if (!window.confirm(`Prepare a fresh receiving address for @${recipient} to receive ${amount} ZEC? This does not send funds. You must approve the transaction separately.`)) return;
    setBusy(true); setError("");
    try {
      if (!("randomUUID" in crypto)) throw new Error("Secure request IDs unavailable.");
      const response = await apiRequest<{address: string; amount_zatoshis: string; expires_at: string}>("/api/v1/aliases/pay/", {
        method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ recipient_alias: recipient, amount_zatoshis: zats }),
      });
      if (!response?.address) throw new Error("No fresh recipient address returned.");
      navigate(`/send?recipient=${encodeURIComponent(response.address)}&zats=${encodeURIComponent(response.amount_zatoshis)}`);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to create alias payment request.");
    } finally { setBusy(false); }
  }
  return <section className="payments-page">
    <div className="dashboard-heading"><div><p className="eyebrow">ZOERDWALLET Merchant</p><h1>Send ZEC to an alias</h1></div></div>
    <p className="audit-note">Enter another ZOERDWALLET user's public alias and the amount. A fresh shielded receiving address will be requested and valid for up to 30 minutes. You will review and explicitly approve the send on the next screen. Never enter a login secret here.</p>
    <section className="payment-create-panel">
      <h2>Recipient</h2>
      <form className="payment-form" onSubmit={submit}>
        <label htmlFor="alias-recipient">Recipient's alias</label>
        <input id="alias-recipient" autoComplete="off" required maxLength={33} placeholder="@jane_payments" value={recipient} onChange={e => setRecipient(e.target.value)} />
        <label htmlFor="alias-amount">Amount in ZEC</label>
        <input id="alias-amount" inputMode="decimal" required placeholder="0.05" value={amount} onChange={e => setAmount(e.target.value)} />
        {error && <p role="alert" className="form-error">{error}</p>}
        <button disabled={busy} type="submit">{busy ? "Preparing…" : "Prepare payment and review"}</button>
      </form>
    </section>
  </section>;
}
