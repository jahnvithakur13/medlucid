import React, { useEffect, useState } from "react";
import { api } from "../api";

const RULES = [
  ["At least 8 characters", (p) => p.length >= 8],
  ["One uppercase letter", (p) => /[A-Z]/.test(p)],
  ["One lowercase letter", (p) => /[a-z]/.test(p)],
  ["One number", (p) => /\d/.test(p)],
  ["One special character (! @ # $ …)", (p) => /[^A-Za-z0-9\s]/.test(p)],
  ["No spaces", (p) => !/\s/.test(p)],
];

export default function ForgotPassword({ onBack, onDone }) {
  const [step, setStep] = useState(1); // 1 = ask for email, 2 = code + new password
  const [identifier, setIdentifier] = useState("");
  const [challenge, setChallenge] = useState(null);
  const [code, setCode] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [cooldown, setCooldown] = useState(0);

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setTimeout(() => setCooldown(cooldown - 1), 1000);
    return () => clearTimeout(t);
  }, [cooldown]);

  const send = async (e) => {
    e?.preventDefault();
    setError(""); setBusy(true);
    try {
      setChallenge(await api("/auth/forgot-password", { method: "POST", body: { identifier: identifier.trim() } }));
      setStep(2); setCooldown(30);
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };

  const reset = async (e) => {
    e.preventDefault();
    setError("");
    if (pw !== pw2) return setError("Passwords do not match.");
    setBusy(true);
    try {
      await api("/auth/reset-password", { method: "POST", body: { challenge_id: challenge.challenge_id, otp: code, new_password: pw } });
      onDone("Password updated. Log in with your new password.");
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };

  const resend = async () => {
    setError("");
    try {
      setChallenge(await api("/auth/forgot-password", { method: "POST", body: { identifier: identifier.trim() } }));
      setCooldown(30);
    } catch (err) { setError(err.message); }
  };

  const allOk = RULES.every(([, ok]) => ok(pw)) && pw === pw2 && code.length === 6;

  return step === 1
    ? <form onSubmit={send}>
        <div className="eyebrow">RESET PASSWORD</div>
        <h2>Forgot your password?</h2>
        <div className="login-sub">Enter the email or mobile number of your account and we'll send you a 6-digit code.</div>
        <label className="form-label">Email or mobile number</label>
        <input className="input" type="text" required autoFocus value={identifier} onChange={(e) => setIdentifier(e.target.value)} placeholder="you@example.com or 98765 43210" />
        {error && <div className="notice" role="alert">{error}</div>}
        <button className="btn btn-danger" disabled={busy} style={{ width: "100%", marginTop: 16 }}>{busy ? "Sending…" : "Send code →"}</button>
        <button type="button" className="btn btn-outline" style={{ width: "100%", marginTop: 10 }} onClick={onBack}>← Back to sign in</button>
      </form>
    : <form onSubmit={reset}>
        <div className="eyebrow">RESET PASSWORD</div>
        <h2>Enter code &amp; new password</h2>
        <div className="login-sub">If an account exists for {identifier}, a code was sent by {challenge.channel === "sms" ? "SMS" : "email"} to it. It expires in 5 minutes.</div>
        <input className="input" inputMode="numeric" autoComplete="one-time-code" autoFocus required maxLength={6} value={code}
          onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} placeholder="••••••" style={{ letterSpacing: 8, fontSize: 22, textAlign: "center" }} />
        <label className="form-label" style={{ marginTop: 12 }}>New password</label>
        <input className="input" type="password" required value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" />
        <ul className="small" style={{ listStyle: "none", padding: 0, margin: "6px 0 0" }}>
          {RULES.map(([label, ok]) => <li key={label} style={{ color: ok(pw) ? "var(--teal-800)" : "#b45309" }}>{ok(pw) ? "✓" : "○"} {label}</li>)}
        </ul>
        <label className="form-label" style={{ marginTop: 12 }}>Confirm new password</label>
        <input className="input" type="password" required value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" />
        {error && <div className="notice" role="alert">{error}</div>}
        <button className="btn btn-danger" disabled={busy || !allOk} style={{ width: "100%", marginTop: 16 }}>{busy ? "Updating…" : "Reset password →"}</button>
        <button type="button" className="btn btn-outline" disabled={cooldown > 0} style={{ width: "100%", marginTop: 10 }} onClick={resend}>{cooldown > 0 ? `Resend code in ${cooldown}s` : "Resend code"}</button>
        <button type="button" className="btn btn-outline" style={{ width: "100%", marginTop: 10 }} onClick={onBack}>← Back to sign in</button>
      </form>;
}
