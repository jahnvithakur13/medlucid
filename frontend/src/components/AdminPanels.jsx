import React, { useEffect, useState } from "react";
import { api, caseNo, displayClass, fmtDate, pct, pillClass, statusLabel } from "../api";
import { CLASS_COLOR, ColumnChart, CountBars, StatTile } from "./viz";

const when = (t) => t ? new Date(t + (String(t).endsWith("Z") ? "" : "Z")).toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "—";
const Card = ({ title, children, note }) => <section className="viz-card" style={{ marginTop: 0 }}><h3>{title}</h3>{children}{note && <div className="vnote">{note}</div>}</section>;
const ICON = { signup: "🆕", login: "🔑", login_failed: "⛔", contact_verified: "✅", password_reset: "🔁", case_created: "🧪", smear_uploaded: "🖼", review_requested: "🙋",
  followup_sent: "✉", decision_accept: "✔", decision_modify: "✎", decision_reject: "✖", decision_refer: "↪", doctor_revoked: "🚫", doctor_restored: "♻" };
const label = (a) => `${ICON[a] || "•"} ${a.replace(/_/g, " ")}`;

export function Overview({ go }) {
  const [an, setAn] = useState(null); const [err, setErr] = useState("");
  useEffect(() => { api("/admin/analytics?days=14").then(setAn).catch(e => setErr(e.message)); }, []);
  if (err) return <div className="notice">{err}</div>;
  if (!an) return <div className="small">Loading…</div>;
  const t = an.totals, d = an.daily;
  const cnt = (o, order) => (order || Object.keys(o)).map(k => ({ name: k, value: o[k] || 0 }));
  return <div style={{ display: "grid", gap: 14 }}>
    <div className="stat-tiles">
      <StatTile label="Patients" value={t.patients} onClick={() => go("people", { users: "patient" })} hint="See all patients" />
      <StatTile label="Doctors" value={t.doctors} onClick={() => go("people", { users: "doctor" })} hint="See all doctors" />
      <StatTile label="Cases" value={t.cases} sub={`${t.awaiting} waiting · ${t.confirmed} confirmed`} onClick={() => go("cases", {})} hint="See all cases" />
      <StatTile label="Doctor decisions" value={t.decisions} sub={t.median_hours_to_decision != null ? `median ${t.median_hours_to_decision} h to decide` : "no decisions yet"} onClick={() => go("activity", { action: "decision_*" })} hint="See every decision in the history" />
      <StatTile label="Follow-up notes" value={t.followups} onClick={() => go("activity", { action: "followup_sent" })} hint="See follow-up notes in the history" />
      <StatTile label="Smear images" value={t.smears} onClick={() => go("activity", { action: "smear_uploaded" })} hint="See image uploads in the history" />
      <StatTile label="Genny chats" value={t.genny_messages} sub="messages" onClick={() => go("chats", { bot: "genny" })} hint="Open Genny conversations" />
      <StatTile label="Clinix chats" value={t.clinix_messages} sub="messages" onClick={() => go("chats", { bot: "clinix" })} hint="Open Clinix conversations" />
    </div>
    <h3 className="sec">People & usage · last 14 days</h3>
    <div className="viz-grid">
      <Card title="New sign-ups"><ColumnChart title="Accounts created" data={d.signups} /></Card>
      <Card title="Logins"><ColumnChart title="Successful logins" data={d.logins} color="#1c5cab" /></Card>
    </div>
    <h3 className="sec">Cases & predictions</h3>
    <div className="viz-grid">
      <Card title="Cases submitted"><ColumnChart title="New cases" data={d.cases} /></Card>
      <Card title="Doctor decisions"><ColumnChart title="Decisions made" data={d.decisions} color="#1c5cab" /></Card>
      <Card title="Predicted class (all cases)"><CountBars items={["Normal", "Minor", "Intermedia", "Major"].map(c => ({ name: displayClass(c), value: an.by_class[c] || 0, color: CLASS_COLOR[c] }))} /></Card>
      <Card title="Case status"><CountBars items={cnt(an.by_status, ["predicted", "under_review", "referred", "confirmed"]).map(i => ({ ...i, name: statusLabel(i.name) }))} /></Card>
      <Card title="Region"><CountBars items={cnt(an.by_region)} /></Card>
      <Card title="Model used"><CountBars items={Object.entries(an.by_variant).map(([k, v]) => ({ name: k === "full" ? "Full (with HbA2 + HbF)" : "CBC-only (low reliability)", value: v }))} /></Card>
    </div>
    <h3 className="sec">Doctors</h3>
    <div className="viz-grid">
      <Card title="Decisions by doctor"><CountBars items={an.doctors.map(x => ({ name: x.name, value: x.decisions, sub: `Agreement with AI: ${x.agreement_pct ?? "—"}% · open cases: ${x.open_cases}` }))} empty="No decisions yet." /></Card>
      <Card title="Decision types"><CountBars items={cnt(an.by_decision, ["accept", "modify", "reject", "refer"])} empty="No decisions yet." /></Card>
    </div>
    <Card title="Doctor workload" note="Agreement = share of a doctor's accept/modify decisions where they accepted the AI. Referrals and rejections are not counted.">
      <table className="dtable"><thead><tr><th>Doctor</th><th>Decisions</th><th>Agreement with AI</th><th>Open cases</th></tr></thead>
        <tbody>{an.doctors.map(x => <tr key={x.name}><td><b>{x.name}</b></td><td>{x.decisions}</td><td>{x.agreement_pct != null ? x.agreement_pct + "%" : "—"}</td><td>{x.open_cases}</td></tr>)}</tbody></table>
    </Card>
    <h3 className="sec">Chat bots</h3>
    <div className="viz-grid">
      <Card title="Genny (patients)"><ColumnChart title="Questions asked" data={d.genny} color="#7a4fa3" /></Card>
      <Card title="Clinix (doctors & admin)"><ColumnChart title="Requests made" data={d.clinix} color="#2a5db7" /></Card>
    </div>
    <Card title="What people do (activity by type)"><CountBars items={Object.entries(an.by_action).map(([k, v]) => ({ name: label(k), value: v }))} /></Card>
  </div>;
}

export function ActivityTab({ openCase, preset = {} }) {
  const [rows, setRows] = useState([]); const [action, setAction] = useState(preset.action || ""); const [role, setRole] = useState(""); const [q, setQ] = useState("");
  const load = () => api(`/admin/activity?limit=200&action=${encodeURIComponent(action)}&role=${encodeURIComponent(role)}&q=${encodeURIComponent(q)}`).then(setRows).catch(() => {});
  useEffect(() => { load(); }, [action, role]);
  return <div>
    <div className="filters-row">
      <select className="input" value={action} onChange={e => setAction(e.target.value)}><option value="">All actions</option><option value="decision_*">all decisions</option>{Object.keys(ICON).map(a => <option key={a} value={a}>{a.replace(/_/g, " ")}</option>)}</select>
      <select className="input" value={role} onChange={e => setRole(e.target.value)}><option value="">All roles</option>{["patient", "doctor", "admin", "unknown"].map(r => <option key={r}>{r}</option>)}</select>
      <input className="input" placeholder="Case # or text…" value={q} onChange={e => setQ(e.target.value)} onKeyDown={e => e.key === "Enter" && load()} />
      <button className="btn btn-primary" onClick={load}>Search</button><span className="small">{rows.length} event(s), newest first</span>
    </div>
    <div style={{ overflowX: "auto" }}><table className="dtable"><thead><tr><th>When</th><th>Who</th><th>Action</th><th>Case</th><th>Detail</th></tr></thead>
      <tbody>{rows.map(r => <tr key={r.id}><td>{when(r.time)}</td><td><b>{r.name || r.actor}</b><small style={{ display: "block", color: "#7b8b91" }}>{r.role}{r.name ? ` · ${r.actor}` : ""}</small></td>
        <td>{label(r.action)}</td><td>{r.case_id ? <a href="#" onClick={e => { e.preventDefault(); openCase(r.case_id); }}>{caseNo(r.case_id)}</a> : "—"}</td><td>{r.detail || "—"}</td></tr>)}
        {rows.length === 0 && <tr><td colSpan={5} className="small">No events match.</td></tr>}</tbody></table></div>
  </div>;
}

export function ChatsTab({ preset = {} }) {
  const [convos, setConvos] = useState([]); const [sel, setSel] = useState(null); const [msgs, setMsgs] = useState([]); const [bot, setBot] = useState(preset.bot || "");
  const [an, setAn] = useState(null);
  useEffect(() => { api("/admin/chats").then(setConvos).catch(() => {}); api("/admin/analytics?days=14").then(setAn).catch(() => {}); }, []);
  useEffect(() => { if (sel) api(`/admin/chats/${sel.user_id}/${sel.bot}`).then(setMsgs).catch(() => {}); }, [sel]);
  const shown = convos.filter(c => !bot || c.bot === bot);
  return <div style={{ display: "grid", gap: 14 }}>
    {an && <div className="viz-grid">
      <Card title="Genny messages per day"><ColumnChart title="Patient questions" data={an.daily.genny} color="#7a4fa3" /></Card>
      <Card title="Clinix requests per day"><ColumnChart title="Staff requests" data={an.daily.clinix} color="#2a5db7" /></Card>
      <Card title="Messages by person"><CountBars items={convos.slice(0, 10).map(c => ({ name: `${c.name} · ${c.bot}`, value: c.messages }))} empty="No chats yet." /></Card>
      <Card title="Bot split"><CountBars items={["genny", "clinix"].map(b => ({ name: b === "genny" ? "Genny (patients)" : "Clinix (staff)", value: convos.filter(c => c.bot === b).reduce((s, c) => s + c.messages, 0), color: b === "genny" ? "#7a4fa3" : "#2a5db7" }))} /></Card>
    </div>}
    <div className="split">
      <section className="viz-card" style={{ marginTop: 0, padding: 0 }}>
        <div style={{ padding: 12 }} className="filters-row"><b>Conversations</b>
          <select className="input" value={bot} onChange={e => setBot(e.target.value)}><option value="">Both bots</option><option value="genny">Genny</option><option value="clinix">Clinix</option></select></div>
        {shown.length === 0 && <div className="small" style={{ padding: 12 }}>No conversations yet.</div>}
        {shown.map(c => <div key={c.user_id + c.bot} className={"convo" + (sel && sel.user_id === c.user_id && sel.bot === c.bot ? " on" : "")} onClick={() => setSel(c)}>
          <b>{c.name}</b> <span className={"pill " + (c.bot === "genny" ? "pill-gen" : "pill-clx")}>{c.bot}</span>
          <div className="small">{c.role} · {c.messages} messages · last {when(c.last)}</div></div>)}
      </section>
      <section className="viz-card" style={{ marginTop: 0 }}>
        <h3>{sel ? `${sel.name} · ${sel.bot}` : "Transcript"}</h3>
        {!sel && <div className="small">Pick a conversation on the left.</div>}
        {msgs.map((m, i) => <div key={i} className={"bubble " + (m.role === "user" ? "me" : "bot")} style={{ maxWidth: "92%", marginBottom: 8, marginLeft: m.role === "user" ? "auto" : 0 }}>
          <div style={{ whiteSpace: "pre-wrap" }}>{m.content}</div><small style={{ opacity: .6 }}>{when(m.time)}</small></div>)}
      </section>
    </div>
  </div>;
}

export function CasesTab({ openCase, preset = {} }) {
  const [data, setData] = useState({ items: [], total: 0 }); const [status, setStatus] = useState(preset.status || ""); const [q, setQ] = useState("");
  const load = () => api(`/admin/cases?status=${status}&q=${encodeURIComponent(q)}`).then(setData).catch(() => {});
  useEffect(() => { load(); }, [status]);
  return <div>
    <div className="filters-row">
      <select className="input" value={status} onChange={e => setStatus(e.target.value)}><option value="">All statuses</option>{["predicted", "under_review", "referred", "confirmed"].map(s => <option key={s} value={s}>{statusLabel(s)}</option>)}</select>
      <input className="input" placeholder="Patient name…" value={q} onChange={e => setQ(e.target.value)} onKeyDown={e => e.key === "Enter" && load()} />
      <button className="btn btn-primary" onClick={load}>Search</button><span className="small">{data.total} case(s)</span>
    </div>
    <div style={{ overflowX: "auto" }}><table className="dtable"><thead><tr><th>Case</th><th>Patient</th><th>Date</th><th>Region</th><th>AI said</th><th>Status</th><th>Doctor</th></tr></thead>
      <tbody>{data.items.map(c => <tr key={c.id} className="click" onClick={() => openCase(c.id)}><td><b>{caseNo(c.id)}</b></td><td>{c.patient}</td><td>{fmtDate(c.created_at)}</td><td>{c.region || "—"}</td>
        <td><span className={"pill " + pillClass(c.predicted)}>{displayClass(c.predicted)} · {pct(c.confidence)}</span></td><td>{statusLabel(c.status)}</td><td>{c.doctor || "—"}</td></tr>)}</tbody></table></div>
  </div>;
}

export function CaseDrawer({ id, onClose }) {
  const [c, setC] = useState(null);
  useEffect(() => { setC(null); api(`/admin/cases/${id}`).then(setC).catch(() => {}); }, [id]);
  return <aside className="drawer" role="dialog" aria-label={`Case ${caseNo(id)}`}>
    <button className="btn btn-outline" style={{ float: "right" }} onClick={onClose}>Close ✕</button>
    <h3>Case {caseNo(id)}</h3>
    {!c ? <div className="small">Loading…</div> : <>
      <div style={{ fontSize: 13 }}><b>{c.patient}</b> · age {c.age ?? "—"} · {c.region || "region n/a"} · {fmtDate(c.created_at)}</div>
      <div style={{ margin: "8px 0" }}><span className={"pill " + pillClass(c.final_class || c.prediction?.class)}>{c.final_class ? `Confirmed: ${displayClass(c.final_class)}` : statusLabel(c.status)}</span>{" "}
        {c.prediction && <span className="small">AI: {displayClass(c.prediction.class)} · {pct(c.prediction.confidence)} · {c.prediction.variant}</span>}</div>
      <div className="small">Doctor: {c.doctor || "not assigned"} · Smear image: {c.has_smear ? "yes" : "no"}</div>
      <div className="mono" style={{ fontSize: 12, margin: "8px 0" }}>Hb {c.labs.hemoglobin ?? "—"} · MCV {c.labs.mcv ?? "—"} · MCH {c.labs.mch ?? "—"} · HbA2 {c.labs.hba2 ?? "—"} · HbF {c.labs.hbf ?? "—"}</div>
      {c.family_history && <div className="small">Family history: {c.family_history}</div>}
      <h4 style={{ margin: "14px 0 4px" }}>Doctor decisions</h4>
      <div className="timeline">{c.decisions.length === 0 ? <div className="small">None yet.</div> : c.decisions.map((d, i) => <div key={i}><b>{d.doctor}</b> — {d.decision}{d.final_class ? ` → ${displayClass(d.final_class)}` : ""}{d.notes ? ` · “${d.notes}”` : ""}<small>{when(d.time)}</small></div>)}</div>
      <h4 style={{ margin: "14px 0 4px" }}>Patient follow-ups</h4>
      <div className="timeline">{c.followups.length === 0 ? <div className="small">None.</div> : c.followups.map((f, i) => <div key={i}>{f.text}<small>{when(f.time)} · {f.seen ? "seen by doctor" : "not yet seen"}</small></div>)}</div>
      <h4 style={{ margin: "14px 0 4px" }}>History of this case</h4>
      <div className="timeline">{c.events.map((e, i) => <div key={i}>{label(e.action)}{e.detail ? ` — ${e.detail}` : ""}<small>{e.role} · {when(e.time)}</small></div>)}</div>
    </>}
  </aside>;
}
