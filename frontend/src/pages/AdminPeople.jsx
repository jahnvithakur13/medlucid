import React, { useEffect, useState } from "react";
import { api, apiBlob, fmtDate, initials } from "../api";
import CountUp from "../components/CountUp";

const NMR_URL = "https://nmr-nmc.abdm.gov.in/nmr/v3/";

// Admin-only viewer for an uploaded document (image shown inline, PDF opens in a new tab).
function DocView({ profileId, kind, label }) {
  const [doc, setDoc] = useState(null);
  const [err, setErr] = useState("");
  const open = async () => {
    setErr("");
    try { const b = await apiBlob(`/admin/doctors/${profileId}/documents/${kind}`); setDoc({ url: URL.createObjectURL(b), pdf: b.type === "application/pdf" }); }
    catch (e) { setErr(e.message); }
  };
  return <div style={{ marginTop: 6 }}>
    {!doc ? <button type="button" className="btn btn-outline" style={{ padding: "6px 10px", fontSize: 9 }} onClick={open}>👁 View {label}</button>
      : doc.pdf ? <a className="btn btn-outline" style={{ padding: "6px 10px", fontSize: 9 }} href={doc.url} target="_blank" rel="noopener noreferrer">Open {label} (PDF) ↗</a>
      : <img src={doc.url} alt={label} style={{ maxWidth: "100%", maxHeight: 320, borderRadius: 6, border: "1px solid #dfe6e7" }} />}
    {err && <span className="small" style={{ color: "#b42" }}> {err}</span>}
  </div>;
}

// One pending doctor: documents, OCR hints, link to the official register, and the approve / reject decision.
function Review({ r, act }) {
  const [checked, setChecked] = useState(false);
  const [note, setNote] = useState("");
  const flag = (v, yes, no) => v === null || v === undefined ? "— not checked" : v ? "✓ " + yes : "⚠ " + no;
  return <div style={{ gridColumn: "1 / -1", background: "#f6faf9", borderRadius: 8, padding: 12, marginTop: 8 }}>
    <b style={{ fontSize: 11 }}>Review — {r.full_name} · {r.nmc_registration_number} · {r.council || "council not given"}</b>
    <div className="small" style={{ margin: "4px 0 8px" }}>Automatic hints (advisory only — you make the decision): number {flag(r.cert_number_found, "found on certificate", "not found on certificate")} · name {flag(r.cert_name_found, "found on certificate", "not found on certificate")}</div>
    <div style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
      <div>{r.has_certificate ? <DocView profileId={r.profile_id} kind="certificate" label="certificate" /> : <span className="small">No certificate uploaded yet.</span>}</div>
      <div>{r.has_id ? <DocView profileId={r.profile_id} kind="id" label="photo ID" /> : <span className="small">No photo ID uploaded yet.</span>}</div>
    </div>
    <div className="small" style={{ marginTop: 10 }}>1. Open the <a href={NMR_URL} target="_blank" rel="noopener noreferrer">NMC National Medical Register ↗</a> (or the State Medical Council register) and search this number. 2. Check the name and that the registration is active.</div>
    <label style={{ display: "flex", gap: 6, alignItems: "center", marginTop: 8, fontSize: 10 }}><input type="checkbox" checked={checked} onChange={e => setChecked(e.target.checked)} /> I checked this number on the official register and the name matches.</label>
    <input className="input" style={{ marginTop: 8 }} placeholder="Note (optional)" value={note} onChange={e => setNote(e.target.value)} maxLength={500} />
    <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
      <button type="button" className="btn btn-primary" disabled={!checked || !r.has_certificate} onClick={() => act(r.profile_id, "approve", { checked_register: checked, note: note || null })}>✓ Approve doctor</button>
      <button type="button" className="btn btn-danger" onClick={() => act(r.profile_id, "reject", { note: note || null })}>Reject</button>
    </div>
  </div>;
}

const PILL = { verified: "pill-approved", rejected: "pill-major", pending: "pill-pending" };

export default function AdminPeople({ initialTab }) {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const load = () => api("/admin/doctors").then(setRows).catch(e => setError(e.message));
  const [users, setUsers] = useState([]);
  const [tab, setTab] = useState(initialTab || "all");
  useEffect(() => { load(); api("/admin/users").then(setUsers).catch(e => setError(e.message)); }, []);

  const act = async (profileId, action, body) => {
    setError("");
    try { await api(`/admin/doctors/${profileId}/${action}`, { method: "POST", body: body || {} }); await load(); }
    catch (e) { setError(e.message); }
  };
  const count = (s) => rows.filter(r => r.status === s).length;
  const ordered = rows;

  return <div>
      <div className="stat-grid">
        <div className="admin-stat green"><label>ACTIVE DOCTORS</label><strong><CountUp value={rows.filter(r => r.status === "verified" && r.nmc_check_status === "verified").length} /></strong></div>
        <div className="admin-stat"><label>{rows.some(r => r.manual) ? "AWAITING YOUR REVIEW" : "NOT IN REGISTRY NOW"}</label><strong><CountUp value={rows.some(r => r.manual) ? count("pending") : rows.filter(r => r.nmc_check_status !== "verified").length} /></strong></div>
        <div className="admin-stat red"><label>REVOKED</label><strong><CountUp value={count("rejected")} /></strong></div>
      </div>
      <h3 style={{ fontSize: 17, margin: "20px 0 4px" }}>Doctor Logins</h3>
      <div className="small" style={{ marginBottom: 10 }}>{rows.some(r => r.manual) ? "Real mode: new doctors upload a certificate and photo ID; you approve them after checking the official register." : "Details were copied from the registry when each doctor signed up. Access is still re-checked against the registry live."}</div>
      {error && <div className="notice">{error}</div>}
      <section className="pending">
        {rows.length === 0 && <div className="small" style={{ padding: 12 }}>No doctor registrations yet.</div>}
        {ordered.map(r => <div className="pending-row" key={r.profile_id}>
          <div style={{ display: "flex", gap: 9, alignItems: "center" }}><div className="avatar" style={{ background: r.status === "rejected" ? "#dce1e2" : "var(--teal-900)" }}>{initials(r.full_name)}</div><div><div className="pending-name">{r.full_name}</div><div className="small">{r.email}</div></div></div>
          <div><div className="small">NMC NUMBER</div><b className="mono" style={{ fontSize: 8, color: r.status === "rejected" ? "#d33" : "var(--teal-800)" }}>{r.nmc_registration_number}</b></div>
          <div className="small">{r.specialty || "Specialty not given"}<br />
            <b style={{ color: r.nmc_check_status === "verified" ? "var(--teal-800)" : "#b45309" }}>{r.nmc_check_status === "verified" ? (r.manual ? "✓ Approved by admin" : "✓ NMC registry match") : "⚠ " + (r.nmc_check_message || "Not checked yet")}</b></div>
          {r.status === "pending" && r.manual && <Review r={r} act={act} />}
          <div>{r.status === "pending" && r.manual ? <span className={"pill " + PILL.pending}>awaiting review</span> : r.status === "rejected"
            ? <><span className={"pill " + PILL.rejected} style={{ marginRight: 5 }}>revoked</span><button className="btn btn-outline" style={{ padding: "7px 12px", fontSize: 8 }} onClick={() => act(r.profile_id, "approve")}>Restore</button></>
            : <button className="btn btn-outline" style={{ padding: "7px 12px", fontSize: 8 }} onClick={() => act(r.profile_id, "reject")}>Revoke access</button>}</div>
        </div>)}
      </section>
      <h3 style={{ fontSize: 17, margin: "26px 0 4px" }}>All Users in the Database</h3>
      <div className="small" style={{ marginBottom: 8 }}>Passwords are stored only as irreversible bcrypt hashes, so they cannot be shown — not even to the admin.</div>
      <div className="role-tabs" style={{ maxWidth: 420 }}>
        {[["all", "All"], ["patient", "Patients"], ["doctor", "Doctors"], ["admin", "Admins"]].map(([v, l]) =>
          <button type="button" key={v} className={"role-tab " + (tab === v ? "active" : "")} onClick={() => setTab(v)}>{l} ({v === "all" ? users.length : users.filter(u => u.role === v).length})</button>)}
      </div>
      <div style={{ overflowX: "auto", marginTop: 10 }}>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 10 }}>
          <thead><tr style={{ textAlign: "left", borderBottom: "2px solid var(--teal-900)" }}>
            {["ID", "Role", "Name", "Email", "Mobile", "Registered", "NMC no.", "Specialty / Council", "Activity"].map(h => <th key={h} style={{ padding: "6px 8px" }}>{h}</th>)}
          </tr></thead>
          <tbody>
            {users.filter(u => tab === "all" || u.role === tab).map(u => <tr key={u.id} style={{ borderBottom: "1px solid #e3eaeb" }}>
              <td style={{ padding: "6px 8px" }}>{u.id}</td>
              <td style={{ padding: "6px 8px" }}><span className={"pill " + (u.role === "doctor" ? "pill-approved" : u.role === "admin" ? "pill-major" : "pill-pending")}>{u.role}</span></td>
              <td style={{ padding: "6px 8px" }}><b>{u.full_name || "—"}</b></td>
              <td style={{ padding: "6px 8px" }}>{u.email || "—"}</td>
              <td style={{ padding: "6px 8px" }}>{u.phone || "—"}</td>
              <td style={{ padding: "6px 8px" }}>{u.registered ? fmtDate(u.registered) : "—"}</td>
              <td className="mono" style={{ padding: "6px 8px" }}>{u.nmc_number || "—"}</td>
              <td style={{ padding: "6px 8px" }}>{u.specialty ? `${u.specialty}${u.council ? " · " + u.council : ""}` : "—"}</td>
              <td style={{ padding: "6px 8px" }}>{u.role === "patient" ? `${u.cases} case(s)` : u.role === "doctor" ? `${u.decisions} decision(s)${u.doctor_status === "rejected" ? " · revoked" : ""}` : "—"}</td>
            </tr>)}
          </tbody>
        </table>
      </div>
  </div>;
}
