import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { apiRequest } from "../api/client";
import { useAuth } from "../auth/AuthProvider";

type Recovered = { token: string; login_key: string };
export function PhraseRecoveryPage() {
  const { adoptSession } = useAuth();
  const [phrase, setPhrase] = useState("");
  const [result, setResult] = useState<Recovered | null>(null);
  const [saved, setSaved] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent) {
    event.preventDefault(); setPending(true); setError("");
    try {
      const response = await apiRequest<Recovered>("/api/v1/auth/recover-with-phrase/", {
        method: "POST", body: JSON.stringify({ recovery_phrase: phrase }),
      });
      if (!response?.login_key || !response.token) throw new Error("Invalid recovery response.");
      setPhrase("");
      setResult(response);
    } catch (e) { setError(e instanceof Error ? e.message : "Could not recover account."); }
    finally { setPending(false); }
  }
  return <main className="auth-layout"><section className="auth-card auth-card-register">
    <p className="eyebrow">ZOERDWALLET</p>
    <h1>Recover account access</h1>
    <p className="auth-lead">This resets your account login secret using the recovery phrase you saved. It does not restore your Zcash wallet seed.</p>
    {error && <p role="alert" className="form-error">{error}</p>}
    {result ? <div className="secret-section">
      <p><strong>Save your new login secret.</strong> The previous login secret and sessions have been revoked. The recovery phrase has been used and cannot be reused.</p>
      <textarea className="secret-value" rows={4} readOnly value={result.login_key} aria-label="New login secret"/>
      <button onClick={() => void navigator.clipboard.writeText(result.login_key)} type="button">Copy new secret</button>
      <label className="secret-confirm"><input type="checkbox" checked={saved} onChange={e=>setSaved(e.target.checked)}/> I have securely saved my new login secret.</label>
      <button disabled={!saved} onClick={() => adoptSession(result.token)} type="button">Open dashboard</button>
    </div> : <form className="auth-register-form" onSubmit={submit}>
      <label htmlFor="recovery-phrase">16-word account recovery phrase</label>
      <textarea id="recovery-phrase" autoComplete="off" rows={5} required value={phrase} onChange={e=>setPhrase(e.target.value)} />
      <button type="submit" disabled={pending}>{pending ? "Checking…" : "Recover access"}</button>
    </form>}
    <p className="auth-footer"><Link to="/login">Back to sign in</Link></p>
  </section></main>;
}
