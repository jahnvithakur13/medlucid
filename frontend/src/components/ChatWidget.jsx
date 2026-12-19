import React, { useEffect, useRef, useState } from "react";
import { api } from "../api";

const GREETING = "Hi, I'm Genny! How may I help you? 👋\nTell me about any symptom or health question — for example how long it has lasted and how severe it is.\n\n⚠️ My answers are only possible predictions, not a final diagnosis or medication advice. Please consult a doctor for confirmation.";
const IDEAS = ["I have fever and a headache for 2 days", "Constant tiredness and pale skin", "Stomach pain after eating", "Trouble sleeping, feeling anxious"];
const EMOJI = "🤗";

// Tiny, safe formatter: **bold** and "- " bullets only. Everything is rendered as React text, never as HTML.
function Rich({ text }) {
  const bold = (line) => line.split(/(\*\*[^*]+\*\*)/g).map((p, i) => p.startsWith("**") && p.endsWith("**") ? <b key={i}>{p.slice(2, -2)}</b> : <span key={i}>{p}</span>);
  const out = []; let items = [];
  const flush = () => { if (items.length) { out.push(<ul key={out.length}>{items}</ul>); items = []; } };
  text.split("\n").forEach((raw, i) => {
    const m = raw.match(/^\s*(?:[-•*]|\d+\.)\s+(.*)$/);
    if (m) items.push(<li key={i}>{bold(m[1])}</li>);
    else { flush(); if (raw.trim()) out.push(<p key={`p${i}`}>{bold(raw)}</p>); }
  });
  flush();
  return <>{out}</>;
}

export default function ChatWidget({ user }) {
  const [open, setOpen] = useState(false);
  const [hint, setHint] = useState(false);       // the little "talking" bubble beside the circle
  const [msgs, setMsgs] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [configured, setConfigured] = useState(true);
  const end = useRef(null);

  useEffect(() => { const t = setTimeout(() => setHint(true), 1200); return () => clearTimeout(t); }, []);
  useEffect(() => { if (open) api("/patient/chat").then(d => { setConfigured(d.configured); setMsgs(d.messages); }).catch(() => {}); }, [open]);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [msgs, busy, open]);

  const send = async (t) => {
    const message = (t ?? text).trim();
    if (!message || busy) return;
    setError(""); setText(""); setBusy(true);
    setMsgs(m => [...m, { role: "user", content: message }]);
    try {
      const r = await api("/patient/chat", { method: "POST", body: { message } });
      setMsgs(m => [...m, { role: "assistant", content: r.reply, emergency: r.emergency }]);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const clear = async () => { await api("/patient/chat", { method: "DELETE" }).catch(() => {}); setMsgs([]); setError(""); };
  const first = (user?.name || "there").split(" ")[0];

  return <>
    {open && <section className="cw-panel" role="dialog" aria-label="Genny, MedLucid health bot">
      <header className="cw-head">
        <span className="cw-avatar">{EMOJI}</span>
        <div><b>Genny</b><small>Your MedLucid health buddy · not a diagnosis</small></div>
        <div className="cw-head-actions">
          {msgs.length > 0 && <button type="button" onClick={clear} title="Clear chat">Clear</button>}
          <button type="button" onClick={() => setOpen(false)} aria-label="Close chat">✕</button>
        </div>
      </header>
      <div className="chat-warn">⚕ General information only — not a diagnosis or final medication; please consult a doctor to confirm. In an emergency call <b>112</b>. Please don't share names or ID numbers. Chats are saved for the clinic admin.</div>
      {!configured && <div className="notice" style={{ margin: 10 }}>Genny isn't switched on yet — the admin needs to add an AI API key to the server.</div>}
      <div className="chat-log" aria-live="polite">
        <div className="bubble bot"><Rich text={GREETING.replace("Hi,", `Hi ${first},`)} /></div>
        {msgs.length === 0 && <div className="chips">{IDEAS.map(i => <button key={i} type="button" className="chip" onClick={() => send(i)} disabled={!configured}>{i}</button>)}</div>}
        {msgs.map((m, i) => <div key={i} className={"bubble " + (m.role === "user" ? "me" : "bot") + (m.emergency ? " alert" : "")}><Rich text={m.content} /></div>)}
        {busy && <div className="bubble bot typing"><span /><span /><span /></div>}
        {error && <div className="bubble bot alert">{error}</div>}
        <div ref={end} />
      </div>
      <form className="chat-input" onSubmit={e => { e.preventDefault(); send(); }}>
        <input className="input" maxLength={1000} placeholder="Type your symptoms…" value={text} onChange={e => setText(e.target.value)} disabled={busy || !configured} aria-label="Message" />
        <button className="btn btn-danger" disabled={busy || !text.trim() || !configured}>➤</button>
      </form>
    </section>}

    {!open && hint && <div className="cw-hint" role="status">
      <button type="button" className="cw-hint-x" onClick={() => setHint(false)} aria-label="Dismiss">✕</button>
      <span onClick={() => { setOpen(true); setHint(false); }}>Hi! I'm Genny 👋<br /><small>How may I help you? Tap to chat</small></span>
    </div>}
    <button type="button" className={"cw-fab" + (open ? " open" : "")} onClick={() => { setOpen(!open); setHint(false); }} aria-label={open ? "Close Genny" : "Chat with Genny"}>
      <span>{open ? "✕" : EMOJI}</span>
    </button>
  </>;
}
