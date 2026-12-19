import React, { useEffect, useState } from "react";
import { api, apiUpload } from "../api";
import Logo from "../components/Logo";

// Shown to a doctor whose account is still pending: upload the registration certificate + photo ID for the admin's review.
export default function DoctorVerification({ user, logout, onVerified }) {
  const [s, setS] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const load = () => api("/doctor/verification").then(v => { setS(v); if (v.status === "verified") onVerified(); }).catch(e => setError(e.message));
  useEffect(() => { load(); const t = setInterval(load, 20000); return () => clearInterval(t); }, []);

  const upload = async (kind, file) => {
    if (!file) return;
    setError(""); setBusy(kind);
    try { setS(await apiUpload(`/doctor/verification/documents/${kind}`, file)); }
    catch (e) { setError(e.message); } finally { setBusy(""); }
  };
  const slot = ({ kind, title, hint, have }) => <div style={{ marginTop: 14 }}>
    <label className="form-label">{title}</label>
    <label className="upload" style={{ cursor: "pointer", display: "block" }}>
      <div><b>{busy === kind ? "Uploading…" : have ? `✓ Uploaded — click to replace` : "Click to choose a file"}</b><div className="small">{hint} · PNG, JPEG or PDF · max 5 MB</div></div>
      <input type="file" accept="image/png,image/jpeg,application/pdf" style={{ display: "none" }} onChange={e => { upload(kind, e.target.files?.[0]); e.target.value = ""; }} />
    </label>
  </div>;

  const manual = s?.mode === "manual";
  const ready = s?.has_certificate && s?.has_id;
  return <div className="login-page">
    <section className="login-left">
      <div className="login-brand"><Logo size={44} textSize={24} /></div>
      <div className="login-hero"><h1>{manual ? "Verify your medical registration." : "Registry check failing."}</h1></div>
    </section>
    <section className="login-right"><div className="login-box">
      <div className="eyebrow">DOCTOR ACCOUNT · {(s?.status || user.doctor_status || "").toUpperCase()}</div>
      <h2>{user.name}</h2>
      {!s && !error && <p className="login-sub">Loading…</p>}
      {s && !manual && <p className="login-sub">Your NMC registration could not be confirmed in the registry right now (it may be inactive, or the registry is unreachable). Try again later or contact the admin.</p>}
      {manual && <>
        <p className="login-sub">Registration <b>{s.nmc_registration_number}</b> · {s.council}. Upload these two documents. An admin will check your number on the NMC / State Medical Council register, then approve your account.</p>
        {slot({ kind: "certificate", title: "REGISTRATION CERTIFICATE *", hint: "Shows your name and registration number", have: s.has_certificate })}
        {s.has_certificate && s.cert_number_found === false && <div className="notice">We couldn't read your registration number on this certificate. Please upload a clearer, straight photo or scan where the number is visible.</div>}
        {s.has_certificate && s.cert_name_found === false && <div className="notice">We couldn't match your name with the certificate. Make sure the name you signed up with matches it.</div>}
        {slot({ kind: "id", title: "PHOTO ID *", hint: "e.g. PAN, passport or driving licence — hide any Aadhaar number", have: s.has_id })}
        <div className="small" style={{ marginTop: 6 }}>Your ID photo is seen only by the admin and is deleted as soon as they decide.</div>
        <div className="notice" style={{ marginTop: 14, background: ready ? "var(--mint)" : undefined, color: ready ? "var(--teal-800)" : undefined }}>
          {ready ? "✓ Documents received — waiting for an admin to review. This page updates by itself." : "Upload both documents to send your account for review."}
        </div>
        {s.status === "pending" && s.note && <div className="small" style={{ marginTop: 6 }}>Admin note: {s.note}</div>}
      </>}
      {error && <div className="notice" role="alert">{error}</div>}
      <button className="btn btn-outline" style={{ width: "100%", marginTop: 16 }} onClick={load}>Check status</button>
      <button className="btn btn-outline" style={{ width: "100%", marginTop: 8 }} onClick={logout}>Log out</button>
    </div></section>
  </div>;
}
