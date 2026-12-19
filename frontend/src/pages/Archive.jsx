import React, { useEffect, useMemo, useState } from "react";
import Sidebar from "../components/Sidebar";
import BottomNav from "../components/BottomNav";
import BackButton from "../components/BackButton";
import { api, caseNo, displayClass, fmtDate, pillClass, statusLabel, CLASSES } from "../api";

export default function Archive({ user, navigate, logout, back, canBack }) {
  const [rows, setRows] = useState([]);
  const [q, setQ] = useState("");
  const [cls, setCls] = useState("All");
  const [error, setError] = useState("");
  useEffect(() => { api("/doctor/archive").then(setRows).catch(e => setError(e.message)); }, []);

  const counts = useMemo(() => Object.fromEntries(CLASSES.map(c => [c, rows.filter(r => r.final_class === c).length])), [rows]);
  const filtered = rows.filter(r =>
    (cls === "All" || r.final_class === cls) &&
    `${caseNo(r.id)} ${r.patient_name} ${r.region || ""}`.toLowerCase().includes(q.toLowerCase()));

  return <div className="app-shell"><div className="page-layout" style={{ minHeight: "100vh" }}><Sidebar active="archive" navigate={navigate} user={user} /><main className="content">
    <BackButton back={back} canBack={canBack} />
    <div className="archive-top"><div><h1 className="page-title">Case Archive</h1><div className="subtitle">All doctor-confirmed screenings · {rows.length} records</div></div><input className="input search" placeholder="Search name or case ID..." value={q} onChange={e => setQ(e.target.value)} /></div>
    <div className="filters mt-16" style={{ background: "transparent", border: 0, padding: 0 }}>
      {["All", ...CLASSES].map(c => <button key={c} className={"filter-btn " + (cls === c ? "active" : "")} onClick={() => setCls(c)}>{c === "All" ? `All (${rows.length})` : `${displayClass(c)} (${counts[c]})`}</button>)}
    </div>
    {error && <div className="notice">{error}</div>}
    <div className="archive-table"><div className="archive-row head"><span>Case ID</span><span>Patient</span><span>Date</span><span>Region</span><span>Hb</span><span>MCV</span><span>HbA2%</span><span>Outcome</span></div>
      {filtered.map(r => <div className="archive-row" key={r.id} style={{ cursor: "pointer" }} onClick={() => navigate("case", { caseId: r.id })}>
        <b>{caseNo(r.id)}</b><b>{r.patient_name}</b><span>{fmtDate(r.created_at)}</span><span>{r.region || "—"}</span>
        <span className="mono">{r.cbc_hb ?? "—"}</span><span className="mono">{r.cbc_mcv ?? "—"}</span><span className="mono">{r.cbc_hba2 ?? "—"}</span>
        <span className={"pill " + pillClass(r.final_class)} title={statusLabel(r.status)}>{displayClass(r.final_class)}</span>
      </div>)}
    </div>
    <div className="small" style={{ textAlign: "right", marginTop: 10 }}>Showing {filtered.length} of {rows.length} · All doctor-confirmed</div>
  </main></div><BottomNav page="archive" navigate={navigate} user={user} logout={logout} /></div>;
}
