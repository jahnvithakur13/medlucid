import React, { useEffect, useRef, useState } from "react";
import { api, caseNo, displayClass, fmtDate, pct, pillClass, statusLabel } from "../api";

const EMOJI = "🧑‍⚕️";

function Result({ r, onOpen }) {
  if (r.kind === "stats") return <div className="rstats">{r.stats.map(s => <div key={s.label}><b>{s.value}</b>{s.label}</div>)}</div>;
  if (r.kind === "users") return <>{r.items.map(u => <div key={u.id} className="rcard" style={{ cursor: "default" }}>
    <b>{u.name}</b> <span className="pill pill-pending">{u.role}</span>
    <small>{u.contact}{u.nmc ? ` · ${u.nmc}` : ""}{u.registry_ok === false ? " · ⚠ registry check failing" : ""} · joined {fmtDate(u.registered)}</small></div>)}</>;
  if (r.kind === "cases") return <>{r.items.map(c => <button type="button" key={c.id} className="rcard" onClick={() => onOpen(c.id)}>
    <b>{c.patient}</b> · {caseNo(c.id)} {c.predicted && <span className={"pill " + pillClass(c.predicted)}>{displayClass(c.predicted)} · {pct(c.confidence)}</span>}
    <small>{statusLabel(c.status)} · {c.region || "region n/a"} · {fmtDate(c.created_at)}{c.has_smear ? " · 🖼" : ""}{c.unread ? ` · ✉ ${c.unread} new` : ""}{c.variant === "cbc_only" ? " · ⚑ CBC-only" : ""}</small></button>)}</>;
  return null;
}

export default function ClinixWidget({ user, navigate }) {
  const [open, setOpen] = useState(false);
  const [hint, setHint] = useState(false);
  const [actions, setActions] = useState([]);
  const [items, setItems] = useState([]);     // {from:"me"|"bot", text, result?}
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const end = useRef(null);
  const admin = user?.role === "admin";

  useEffect(() => { const t = setTimeout(() => setHint(true), 1500); return () => clearTimeout(t); }, []);
  useEffect(() => {
    if (!open) return;
    api("/clinix/actions").then(setActions).catch(() => {});
    api("/clinix/history").then(h => setItems(h.map(m => ({ from: m.role === "user" ? "me" : "bot", text: m.content })))).catch(() => {});
  }, [open]);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [items, busy, open]);

  const openCase = (id) => admin ? window.dispatchEvent(new CustomEvent("medlucid:open-case", { detail: id })) : navigate("case", { caseId: id });
  const ask = async (body, shown) => {
    if (busy) return;
    setError(""); setBusy(true); setItems(i => [...i, { from: "me", text: shown }]);
    try {
      const r = await api("/clinix/query", { method: "POST", body });
      setItems(i => [...i, { from: "bot", text: r.summary, result: r }]);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const send = () => { const t = text.trim(); if (t) { setText(""); ask({ text: t }, t); } };
  const name = (user?.name || "").replace(/^Dr\.?\s*/i, "").split(" ")[0] || "there";

  return <>
    {open && <section className="cw-panel wide" role="dialog" aria-label="Clinix, records assistant">
      <header className="cw-head clinix">
        <span className="cw-avatar">{EMOJI}</span>
        <div><b>Clinix</b><small>Your records assistant · {admin ? "all clinic data" : "your cases"}</small></div>
        <div className="cw-head-actions">{items.length > 0 && <button type="button" onClick={() => setItems([])}>Clear</button>}<button type="button" onClick={() => setOpen(false)} aria-label="Close Clinix">✕</button></div>
      </header>
      <div className="chat-log" aria-live="polite">
        <div className="bubble bot">Hi {name}, I'm <b>Clinix</b> 👋 I can pull up {admin ? "cases, patients, doctors and numbers" : "your cases, follow-ups and stats"} in a click. Pick a quick action or just ask — e.g. “urgent rural cases this week”.</div>
        <div className="chips">{actions.map(a => <button key={a.id} type="button" className="chip" disabled={busy} onClick={() => ask({ action: a.id }, a.label)}>{a.label}</button>)}</div>
        {items.map((m, i) => <div key={i} className={"bubble " + (m.from === "me" ? "me" : "bot")} style={m.result && m.result.kind !== "text" ? { maxWidth: "100%", width: "100%" } : undefined}>
          <div>{m.text}</div>{m.result && <div style={{ marginTop: 6 }}><Result r={m.result} onOpen={openCase} /></div>}</div>)}
        {busy && <div className="bubble bot typing"><span /><span /><span /></div>}
        {error && <div className="bubble bot alert">{error}</div>}
        <div ref={end} />
      </div>
      <div className="chat-warn" style={{ background: "#eef4f3", color: "#47646b" }}>Results come straight from the database, limited to what you may see. Your requests are logged for the admin.</div>
      <form className="chat-input" onSubmit={e => { e.preventDefault(); send(); }}>
        <input className="input" maxLength={300} placeholder="Ask for records… e.g. Intermedia cases waiting" value={text} onChange={e => setText(e.target.value)} disabled={busy} aria-label="Request" />
        <button className="btn btn-danger" disabled={busy || !text.trim()}>➤</button>
      </form>
    </section>}
    {!open && hint && <div className="cw-hint" role="status">
      <button type="button" className="cw-hint-x" onClick={() => setHint(false)} aria-label="Dismiss">✕</button>
      <span onClick={() => { setOpen(true); setHint(false); }}>Hi! I'm Clinix 🩺<br /><small>Need a record fast? Tap me</small></span>
    </div>}
    <button type="button" className={"cw-fab clinix" + (open ? " open" : "")} onClick={() => { setOpen(!open); setHint(false); }} aria-label={open ? "Close Clinix" : "Open Clinix"}><span>{open ? "✕" : EMOJI}</span></button>
  </>;
}
