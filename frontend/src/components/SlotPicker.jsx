import React, { useEffect, useMemo, useState } from "react";
import { api, slotParts } from "../api";

// Shows a doctor's free consultation times (clinic time, IST) as day tabs + time buttons.
export default function SlotPicker({ path, value, onChange }) {
  const [slots, setSlots] = useState(null);
  const [error, setError] = useState("");
  const [day, setDay] = useState("");
  useEffect(() => {
    let alive = true;
    setSlots(null); setError("");
    api(path).then(r => { if (alive) { setSlots(r.slots); setDay(r.slots[0]?.slice(0, 10) || ""); } })
      .catch(e => alive && setError(e.message));
    return () => { alive = false; };
  }, [path]);
  const days = useMemo(() => [...new Set((slots || []).map(s => s.slice(0, 10)))], [slots]);
  if (error) return <div className="notice">{error}</div>;
  if (!slots) return <div className="small">Loading available times…</div>;
  if (!slots.length) return <div className="small">No free slots in the next week.</div>;
  return <div>
    <div className="filters" style={{ background: "transparent", border: 0, padding: 0, flexWrap: "wrap" }}>
      {days.map(d => <button type="button" key={d} className={"filter-btn " + (day === d ? "active" : "")} onClick={() => setDay(d)}>{slotParts(d + "T00:00").day}</button>)}
    </div>
    <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8 }}>
      {slots.filter(s => s.startsWith(day)).map(s => <button type="button" key={s} className={"btn " + (value === s ? "btn-primary" : "btn-outline")} style={{ padding: "6px 10px" }} onClick={() => onChange(s)}>{slotParts(s).time}</button>)}
    </div>
    <div className="small" style={{ marginTop: 4 }}>Times are clinic hours in IST (Mon–Sat, 10 AM – 5 PM).</div>
  </div>;
}
