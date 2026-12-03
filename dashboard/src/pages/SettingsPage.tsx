import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { apiRequest } from "../api/client";
import { setRecoveryEmail } from "../api/queries";

type RecoveryStatus = { configured: boolean; recovers: string; wallet_seed_recovery: boolean };
type RecoveryIssue = { recovery_phrase: string; display_once: boolean };

export function SettingsPage() {
  const [status, setStatus] = useState<RecoveryStatus | null>(null);
  const [phrase, setPhrase] = useState("");
  const [saved, setSaved] = useState(false);
  const [loginSecret, setLoginSecret] = useState("");
  const [recoveryEmail, setRecoveryEmailValue] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    void apiRequest<RecoveryStatus>("/api/v1/auth/recovery-phrase/")
      .then(data => { if (data) setStatus(data); })
      .catch(err => setError(err instanceof Error ? err.message : "Unable to load account settings."));
  }, []);
  async function generate(event: FormEvent) {
    event.preventDefault();
    if (status?.configured && !window.confirm("Replace your existing recovery phrase? The old one will stop working.")) return;
    setPending(true); setError(""); setNotice(""); setPhrase(""); setSaved(false);
    try {
      const result = await apiRequest<RecoveryIssue>("/api/v1/auth/recovery-phrase/", {
        method: "POST", body: JSON.stringify({ login_key: loginSecret }),
      });
      if (!result) throw new Error("No recovery phrase returned.");
      setPhrase(result.recovery_phrase); setLoginSecret("");
      setStatus({ configured: true, recovers: "account_access_only", wallet_seed_recovery: false });
    } catch(e) { setError(e instanceof Error ? e.message : "Cannot generate recovery phrase."); }
    finally { setPending(false); }
  }
  async function saveEmail(event: FormEvent) {
    event.preventDefault();
    setPending(true); setError(""); setNotice("");
    try {
      await setRecoveryEmail(recoveryEmail, loginSecret);
      setNotice("Verification link requested. This address is usable for recovery only after verification.");
      setRecoveryEmailValue(""); setLoginSecret("");
    } catch(e) { setError(e instanceof Error ? e.message : "Unable to send verification."); }
    finally { setPending(false); }
  }
  return <section className="payments-page" aria-labelledby="settings-title">
    <div className="dashboard-heading"><div><p className="eyebrow">ZOERDWALLET Merchant</p><h1 id="settings-title">Account settings</h1></div></div>
    {error && <p role="alert" className="form-error">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    <section className="payment-create-panel">
      <h2>Wallet aliases</h2>
      <p>Create a public username people can use to find your wallet. Never share your login secret.</p>
      <Link to="/recurring">Manage aliases and recurring schedules</Link>
    </section>
    <section className="payment-create-panel">
      <h2>Account recovery phrase</h2>
      <p>{status?.configured ? "A recovery phrase is configured." : "No recovery phrase configured yet."}</p>
      <p>This phrase can reset your ZOERDWALLET account login secret. It is <strong>not</strong> your Zcash wallet seed, cannot recover funds from a missing wallet backup, and must never be entered on another website.</p>
      {phrase ? <div className="secret-section">
        <p><strong>Save this phrase offline now.</strong> It will not be shown again. Anyone with it can reset account access.</p>
        <textarea className="secret-value" readOnly rows={5} value={phrase} aria-label="One-time recovery phrase" />
        <button type="button" onClick={() => void navigator.clipboard.writeText(phrase)}>Copy recovery phrase</button>
        <label className="secret-confirm"><input type="checkbox" checked={saved} onChange={e => setSaved(e.target.checked)} /> I saved this securely offline.</label>
        <button disabled={!saved} type="button" onClick={() => { setPhrase(""); setSaved(false); }}>Hide phrase permanently</button>
      </div> : <form className="payment-form" onSubmit={generate}>
        <label htmlFor="phrase-secret">Confirm current login secret</label>
        <input id="phrase-secret" type="password" autoComplete="off" required value={loginSecret} onChange={e => setLoginSecret(e.target.value)} />
        <button disabled={pending} type="submit">{status?.configured ? "Replace recovery phrase" : "Generate recovery phrase"}</button>
      </form>}
    </section>
    <section className="payment-create-panel">
      <h2>Optional recovery email</h2>
      <p>Email is optional. Recovery access is activated only after verification. Email delivery has not yet been fully live-tested.</p>
      <form className="payment-form" onSubmit={saveEmail}>
        <label htmlFor="settings-email">Recovery email</label>
        <input id="settings-email" type="email" required value={recoveryEmail} onChange={e => setRecoveryEmailValue(e.target.value)} />
        <label htmlFor="settings-email-secret">Confirm login secret</label>
        <input id="settings-email-secret" type="password" required autoComplete="off" value={loginSecret} onChange={e => setLoginSecret(e.target.value)} />
        <button type="submit" disabled={pending}>Send email verification</button>
      </form>
    </section>
    <section className="payment-create-panel">
      <h2>NFC account card</h2>
      <p>Link or revoke a card used for identification. Card payments remain disabled.</p>
      <Link to="/cards">Manage NFC cards</Link>
    </section>
  </section>;
}
