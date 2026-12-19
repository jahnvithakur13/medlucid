import React, { useState } from "react";
import { api, caseNo, fmtSlot } from "../api";
import SlotPicker from "./SlotPicker";

// Book a video / in-person consultation with one verified doctor for one of the patient's cases.
export default function BookConsult({ doctor, cases, defaultCaseId, onBooked, onClose }) {
  const [caseId, setCaseId] = useState(defaultCaseId || cases[0]?.id || "");
  const [mode, setMode] = useState("video");
  const [slot, setSlot] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");

  const submit = async () => {
    setBusy(true); setError("");
    try {
      const r = await api("/patient/appointments", { method: "POST", body: { case_id: Number(caseId), doctor_id: doctor.user_id, scheduled_time: slot, mode } });
      setDone(r.message); onBooked && onBooked();
    } catch (e) { setError(e.message); setSlot(""); } finally { setBusy(false); }
  };

  if (!cases.length) return <div className="notice">Submit a screening first — a consultation is booked for one of your cases.</div>;
  if (done) return <div className="notice" style={{ background: "var(--mint)", color: "var(--teal-800)" }}>✓ {done}. {fmtSlot(slot)} · {mode === "video" ? "video call" : "in person"}. You'll see the confirmation under "My appointments".
    <button type="button" className="btn btn-outline" style={{ marginLeft: 8 }} onClick={onClose}>Close</button></div>;
  return <div style={{ background: "#f6faf9", borderRadius: 8, padding: 12, marginTop: 8 }}>
    <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
      <div><label className="form-label">For which case</label>
        <select className="input" value={caseId} onChange={e => setCaseId(e.target.value)}>
          {cases.map(c => <option key={c.id} value={c.id}>Case {caseNo(c.id)}</option>)}
        </select></div>
      <div><label className="form-label">How</label>
        <div style={{ display: "flex", gap: 6 }}>
          <button type="button" className={"btn " + (mode === "video" ? "btn-primary" : "btn-outline")} onClick={() => setMode("video")}>📹 Video call</button>
          <button type="button" className={"btn " + (mode === "in_person" ? "btn-primary" : "btn-outline")} onClick={() => setMode("in_person")}>🏥 In person</button>
        </div></div>
    </div>
    <label className="form-label" style={{ marginTop: 10 }}>Pick a time</label>
    <SlotPicker path={`/patient/doctors/${doctor.user_id}/slots`} value={slot} onChange={setSlot} />
    {error && <div className="notice" role="alert" style={{ marginTop: 8 }}>{error}</div>}
    <div style={{ display: "flex", gap: 8, marginTop: 10, alignItems: "center" }}>
      <button type="button" className="btn btn-primary" disabled={!slot || !caseId || busy} onClick={submit}>{busy ? "Requesting…" : slot ? `Request ${fmtSlot(slot)}` : "Choose a time"}</button>
      <button type="button" className="btn btn-outline" onClick={onClose}>Cancel</button>
    </div>
    <div className="small" style={{ marginTop: 4 }}>The doctor must confirm. Your case and report image will be visible to them.</div>
  </div>;
}
