import React, { useEffect, useState } from "react";
import { api } from "../api";
import ForgotPassword from "./ForgotPassword";
import Logo from "../components/Logo";
import About from "../components/About";

const RULES = [
  ["At least 8 characters", (p) => p.length >= 8],
  ["One uppercase letter", (p) => /[A-Z]/.test(p)],
  ["One lowercase letter", (p) => /[a-z]/.test(p)],
  ["One number", (p) => /\d/.test(p)],
  ["One special character (! @ # $ …)", (p) => /[^A-Za-z0-9\s]/.test(p)],
  ["No spaces", (p) => !/\s/.test(p)],
];


const DROPS = [[8, 14, 11, 0], [22, 22, 14, 3], [38, 12, 10, 6], [55, 18, 13, 1.5], [70, 10, 9, 4.5], [84, 20, 15, 2], [93, 12, 12, 7]];
const FEATURES = [
  ["🧠", "Explainable AI", "See which values drove every result"],
  ["🩺", "Doctor-reviewed", "A verified hematologist confirms each case"],
  ["📍", "Nearby specialists", "Find and book thalassemia doctors, video or in person"],
];

export default function Login({ onLogin }) {
  const [mode, setMode] = useState("login");
  const [role, setRole] = useState("Patient");
  const [form, setForm] = useState({ identifier: "", password: "", full_name: "", nmc: "", council: "", specialty: "Hematology" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [challenge, setChallenge] = useState(null); // set after step 1: { challenge_id, channel, sent_to }
  const [code, setCode] = useState("");
  const [cooldown, setCooldown] = useState(0);
  const [forgot, setForgot] = useState(false);
  const [showPw, setShowPw] = useState(false);
  const [info, setInfo] = useState("");
  const [about, setAbout] = useState(null);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const registering = mode === "register";

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setTimeout(() => setCooldown(cooldown - 1), 1000);
    return () => clearTimeout(t);
  }, [cooldown]);

  const startOtp = (c) => { setChallenge(c); setCode(""); setCooldown(30); };

  const verify = async (e) => {
    e.preventDefault();
    setError(""); setBusy(true);
    try {
      onLogin(await api("/auth/verify-otp", { method: "POST", body: { challenge_id: challenge.challenge_id, otp: code } }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const resend = async () => {
    setError("");
    try {
      const c = await api("/auth/resend-otp", { method: "POST", body: { challenge_id: challenge.challenge_id } });
      setChallenge(c); setCode(""); setCooldown(30);
    } catch (err) {
      setError(err.message);
    }
  };

  const submit = async (e) => {
    e.preventDefault();
    setError(""); setBusy(true);
    try {
      const res = registering
        ? await api("/auth/register", { method: "POST", body: {
            identifier: form.identifier.trim(), password: form.password, full_name: form.full_name.trim(),
            role: role.toLowerCase(), nmc_registration_number: role === "Doctor" ? form.nmc.trim() : null,
            council: role === "Doctor" ? form.council.trim() || null : null, specialty: role === "Doctor" ? form.specialty.trim() || null : null } })
        : await api("/auth/login", { method: "POST", body: { identifier: form.identifier.trim(), password: form.password } });
      if (registering) startOtp(res); else onLogin(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const switchMode = (next) => {
    setMode(next); setError("");
    if (next === "register" && role === "Admin") setRole("Patient");
  };
  const roles = registering ? ["Patient", "Doctor"] : ["Patient", "Doctor", "Admin"];

  return <div className="login-page">
    <section className="login-left">
      <div className="blob b1" /><div className="blob b2" /><div className="blob b3" />
      {DROPS.map((d, i) => <span key={i} className="fdrop" style={{ left: d[0] + "%", width: d[1], height: d[1] * 1.3, animationDuration: d[2] + "s", animationDelay: d[3] + "s" }} />)}
      <div className="login-brand"><Logo size={52} textSize={28} /></div>
      <div className="login-hero">
        <h1>Clarity in every <span className="grad">thalassemia</span> screening.</h1>
        <p>Explainable, fairness-audited, doctor-verified AI decision support — built around one disease, done properly.</p>
        <svg className="ecg" viewBox="0 0 300 40" aria-hidden="true"><path d="M0 22 H70 L80 22 L88 6 L98 36 L108 14 L114 22 H170 L180 22 L188 8 L198 34 L208 16 L214 22 H300" /></svg>
        <div className="intro-card">
          <b>What is thalassemia?</b>
          <p>An inherited blood disorder in which the body can't make enough healthy hemoglobin, causing anemia. Many carriers feel completely fine — so a simple blood test is the only way to know.</p>
          <div className="intro-stats"><span><strong>4.5%</strong> of the world carries a gene variant</span><span><strong>40–50M</strong> carriers in India</span><span><strong>8–10K</strong> babies with major each year</span></div>
          <div className="intro-links"><button type="button" onClick={() => setAbout("thalassemia")}>Learn more →</button><button type="button" onClick={() => setAbout("project")}>About us · Our vision</button></div>
        </div>
        <ul className="feature-cards">
          {FEATURES.map(([icon, title, text], i) => <li key={title} style={{ animationDelay: 0.5 + i * 0.12 + "s" }}><span className="fc-icon">{icon}</span><div><b>{title}</b><small>{text}</small></div></li>)}
        </ul>
      </div>
    </section>
    <section className="login-right">
      <div className="login-mobile-brand"><Logo size={44} textSize={24} /></div>
      <div className="login-about-link"><button type="button" onClick={() => setAbout("thalassemia")}>🧬 About thalassemia</button><button type="button" onClick={() => setAbout("project")}>💡 About MedLucid</button><button type="button" onClick={() => setAbout("team")}>👩‍💻 Our team</button></div>
      <div className="login-box" key={forgot ? "forgot" : challenge ? "otp" : mode}>
        {forgot ? <ForgotPassword onBack={() => setForgot(false)} onDone={(m) => { setForgot(false); setInfo(m); setMode("login"); }} />
        : challenge ? <form onSubmit={verify}>
          <div className="eyebrow">VERIFICATION</div>
          <h2>Enter your code</h2>
          <div className="login-sub">We sent a 6-digit code by {challenge.channel === "sms" ? "SMS" : "email"} to {challenge.sent_to}. It expires in {Math.round(challenge.expires_in / 60)} minutes.</div>
          <input className="input" inputMode="numeric" autoComplete="one-time-code" autoFocus required maxLength={6} pattern="\d{6}"
            value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} placeholder="••••••"
            style={{ letterSpacing: 8, fontSize: 22, textAlign: "center" }} />
          {error && <div className="notice" role="alert">{error}</div>}
          <button className="btn btn-danger" disabled={busy || code.length !== 6} style={{ width: "100%", marginTop: 16 }}>{busy ? "Verifying…" : "Verify & continue →"}</button>
          <button type="button" className="btn btn-outline" disabled={cooldown > 0} style={{ width: "100%", marginTop: 10 }} onClick={resend}>
            {cooldown > 0 ? `Resend code in ${cooldown}s` : "Resend code"}
          </button>
          <button type="button" className="btn btn-outline" style={{ width: "100%", marginTop: 10 }} onClick={() => { setChallenge(null); setError(""); }}>← Back</button>
        </form> : <>
        <div className="eyebrow">{registering ? "NEW ACCOUNT" : "WELCOME BACK"}</div>
        <h2>{registering ? "Create your account" : "Sign in to continue"}</h2>
        <div className="login-sub">{registering ? "Choose an account type." : "Choose your role, then log in."}</div>
        <div className="role-tabs">
          {roles.map(r => <button type="button" key={r} className={"role-tab " + (role === r ? "active" : "")} onClick={() => setRole(r)}>{r === "Patient" ? "🩺" : r === "Doctor" ? "♧" : "▣"} {r}</button>)}
        </div>
        <form onSubmit={submit}>
          {registering && <>
            <label className="form-label">Full name</label>
            <input className="input" required value={form.full_name} onChange={set("full_name")} placeholder={role === "Doctor" ? "Dr. Full Name" : "Your name"} />
          </>}
          <label className="form-label" style={{ marginTop: registering ? 12 : 0 }}>Email or mobile number</label>
          <input className="input" type="text" required autoComplete="username" value={form.identifier} onChange={set("identifier")} placeholder="you@example.com or 98765 43210" />
          <label className="form-label" style={{ marginTop: 12 }}>Password</label>
          <div style={{ position: "relative" }}>
            <input className="input" type={showPw ? "text" : "password"} required value={form.password} onChange={set("password")} placeholder="••••••••" autoComplete={registering ? "new-password" : "current-password"} style={{ paddingRight: 56 }} />
            <button type="button" onClick={() => setShowPw(!showPw)} aria-label={showPw ? "Hide password" : "Show password"}
              style={{ position: "absolute", right: 8, top: "50%", transform: "translateY(-50%)", background: "none", border: 0, cursor: "pointer", fontSize: 10, color: "var(--teal-800)" }}>{showPw ? "Hide" : "Show"}</button>
          </div>
          {registering && <ul className="small" style={{ listStyle: "none", padding: 0, margin: "6px 0 0" }}>
            {RULES.map(([label, ok]) => <li key={label} style={{ color: ok(form.password) ? "var(--teal-800)" : "#b45309" }}>{ok(form.password) ? "✓" : "○"} {label}</li>)}
          </ul>}
          {registering && <div className="small" style={{ marginTop: 6 }}>We'll send a 6-digit code to this email or mobile number to confirm it's yours.</div>}
          {registering && role === "Doctor" && <>
            <label className="form-label" style={{ marginTop: 12 }}>NMC registration number</label>
            <input className="input" required value={form.nmc} onChange={set("nmc")} placeholder="NMC-1234-XX" />
            <label className="form-label" style={{ marginTop: 12 }}>Medical council you are registered with</label>
            <input className="input" required value={form.council} onChange={set("council")} placeholder="e.g. Delhi Medical Council" />
            <label className="form-label" style={{ marginTop: 12 }}>Speciality</label>
            <input className="input" required value={form.specialty} onChange={set("specialty")} placeholder="e.g. Hematology" />
            <div className="small" style={{ marginTop: 6 }}>After signing up you will upload your registration certificate and a photo ID. An admin checks them against the medical council register before you get access.</div>
          </>}
          {!registering && <div style={{ textAlign: "right", marginTop: 8 }}>
            <button type="button" style={{ background: "none", border: 0, padding: 0, color: "var(--teal-800)", cursor: "pointer", textDecoration: "underline", fontSize: 11 }}
              onClick={() => { setForgot(true); setInfo(""); setError(""); }}>Forgot password?</button>
          </div>}
          {info && <div className="notice" style={{ background: "var(--mint)" }}>{info}</div>}
          {error && <div className="notice" role="alert">{error}</div>}
          <button className="btn btn-danger" disabled={busy || (registering && !RULES.every(([, ok]) => ok(form.password)))} style={{ width: "100%", marginTop: 16 }}>
            {busy ? "Please wait…" : registering ? `Create ${role} account →` : `Log In as ${role} →`}
          </button>
        </form>
        <div className="divider">{registering ? "ALREADY REGISTERED" : "NEW TO MEDLUCID"}</div>
        <button type="button" className="btn btn-outline" style={{ width: "100%" }} onClick={() => switchMode(registering ? "login" : "register")}>
          {registering ? "Back to sign in" : "Create an account"}
        </button>
        </>}
        {!challenge && !forgot && <div className="notice"><b>Doctor accounts</b> need an NMC registration number that is checked against the registry when you sign up.</div>}
      </div>
    </section>
    {about && <About initialTab={about} onClose={() => setAbout(null)} />}
  </div>;
}
