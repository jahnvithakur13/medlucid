import React, { useEffect, useState } from "react";
import Sidebar from "../components/Sidebar";
import BottomNav from "../components/BottomNav";
import BackButton from "../components/BackButton";
import { ClassMixBar } from "../components/viz";
import { useRequests } from "../components/useRequests";
import { api, caseNo, displayClass, fmt, pct, pillClass, statusLabel } from "../api";

const ROW = { Normal: "normal", Minor: "trait", Intermedia: "inter", Major: "major" };
const FILTERS = [["All", null], ["Major", "Major"], ["Intermedia", "Intermedia"], ["Trait", "Minor"], ["Normal", "Normal"]];

export default function Queue({ user, navigate, logout, back, canBack }) {
  const [cases, setCases] = useState(null);
  const [trust, setTrust] = useState(null);
  const [unread, setUnread] = useState({ total: 0, by_case: {} });
  const [filter, setFilter] = useState("All");
  const [error, setError] = useState("");
  const asks = useRequests(true);

  useEffect(() => {
    api("/doctor/case-queue").then(setCases).catch(e => { setError(e.message); setCases([]); });
    api("/doctor/trust-score").then(setTrust).catch(() => {});
    api("/doctor/status-updates/unread").then(setUnread).catch(() => {});
  }, []);

  const wanted = FILTERS.find(([label]) => label === filter)[1];
  const filtered = (cases || []).filter(c => !wanted || c.prediction?.predicted_class === wanted);
  const cbcOnly = (cases || []).filter(c => c.prediction?.model_variant === "cbc_only").length;

  return <div className="doctor-layout">
    <Sidebar active="queue" navigate={navigate} user={user} />
    <main className="doctor-content">
      <BackButton back={back} canBack={canBack} />
      <div className="queue-head">
        <div><h1>Case Queue</h1><div className="subtitle">Newest first · unassigned cases plus cases assigned to you</div></div>
        <div>
          <span className="pill pill-approved">{trust?.agreement_rate != null ? `${pct(trust.agreement_rate)} AI agreement · ${trust.total_reviewed} reviewed` : "No reviews yet"}</span>{" "}
          {unread.total > 0 && <span className="pill pill-pending" title="Patients sent follow-up notes you have not read yet">✉ {unread.total} new follow-up{unread.total > 1 ? "s" : ""}</span>}{" "}
          {cbcOnly > 0 && <span className="pill pill-major" title="No HbA2/HbF supplied — the CBC-only model is much less reliable">⚑ {cbcOnly} CBC-only</span>}
        </div>
      </div>
      {asks.requested > 0 && <section className="card" role="status" style={{ padding: 14, marginBottom: 12, borderLeft: "4px solid var(--crimson)", display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
        <div><b>{asks.video_requested > 0 ? "📹 " : "📅 "}{asks.requested} consultation request{asks.requested > 1 ? "s" : ""} waiting for you</b>
          <div className="small">{asks.video_requested} video · {asks.requested - asks.video_requested} in person — confirm, reschedule or decline.</div></div>
        <button className="btn btn-primary" onClick={() => navigate("appointments")}>Review requests →</button>
      </section>}
      {cases && cases.length > 0 && <section className="viz-card" style={{ marginTop: 0, marginBottom: 12 }}>
        <h3>Queue at a glance · {cases.length} waiting</h3>
        <ClassMixBar counts={Object.fromEntries(FILTERS.slice(1).map(([, k]) => [k, cases.filter(c => c.prediction?.predicted_class === k).length]))} total={cases.length} />
      </section>}
      <div className="filters">
        {FILTERS.map(([label]) => <button className={"filter-btn " + (filter === label ? "active" : "")} onClick={() => setFilter(label)} key={label}>{label}</button>)}
        <span style={{ marginLeft: "auto", fontSize: 8, color: "#8a969b" }}>{cases ? `${filtered.length} of ${cases.length} cases` : "Loading…"}</span>
      </div>
      {error && <div className="notice">{error}</div>}
      {cases && filtered.length === 0 && !error && <div className="card" style={{ padding: 16, fontSize: 10 }}>No cases waiting for review.</div>}
      {filtered.map(c => {
        const cls = c.prediction?.predicted_class;
        const kind = c.status === "referred" ? "referred" : ROW[cls] || "normal";
        const urgent = cls === "Major" || cls === "Intermedia";
        return <div key={c.id} className={"queue-row " + kind}>
          <div className="patient-dot">{kind === "referred" ? "↪" : "♦"}</div>
          <div><div className="queue-name">{c.patient_name}</div><div className="queue-meta">Case {caseNo(c.id)} · {c.region || "Region n/a"} · {statusLabel(c.status)}{c.has_smear ? " · 🖼 smear image" : ""}{unread.by_case[c.id] ? ` · ✉ ${unread.by_case[c.id]} new` : ""}</div></div>
          <span className={"pill " + pillClass(cls)}>{displayClass(cls)} · {pct(c.prediction?.confidence)}</span>
          <div className="metrics"><span>Hb {fmt(c.cbc_hb)}</span><span>MCV {fmt(c.cbc_mcv)}</span><span>HbA2% {fmt(c.cbc_hba2)}</span></div>
          <button className={"btn " + (urgent ? "btn-danger" : "")} onClick={() => navigate("case", { caseId: c.id })}>{urgent ? "Priority Review →" : "View →"}</button>
        </div>;
      })}
    </main>
    <BottomNav page="queue" navigate={navigate} user={user} logout={logout} />
  </div>;
}
