import React, { useEffect, useState } from "react";
import Sidebar from "../components/Sidebar";
import BottomNav from "../components/BottomNav";
import BackButton from "../components/BackButton";
import SlotPicker from "../components/SlotPicker";
import { refreshRequests } from "../components/useRequests";
import { api, apptLabel, apptPill, caseNo, fmtSlot } from "../api";

// Doctor side: set where you practise (for "nearby doctors"), and confirm / decline / reschedule consultation requests.
export default function Appointments({ user, navigate, logout, back, canBack }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [moving, setMoving] = useState(null);
  const [slot, setSlot] = useState("");
  const [loc, setLoc] = useState({ clinic_name: "", clinic_address: "", city: "", latitude: "", longitude: "" });
  const [busy, setBusy] = useState(false);

  const load = () => api("/doctor/appointments").then(setRows).catch(e => { setError(e.message); setRows([]); });
  useEffect(() => {
    load();
    api("/doctor/me").then(m => setLoc({ clinic_name: m.clinic_name || "", clinic_address: m.clinic_address || "", city: m.city || "", latitude: m.latitude ?? "", longitude: m.longitude ?? "" })).catch(() => {});
  }, []);

  const respond = async (id, body) => {
    setError(""); setMsg("");
    try { await api(`/doctor/appointments/${id}/respond`, { method: "POST", body }); setMoving(null); setSlot(""); setMsg("Updated."); await load(); refreshRequests(); }
    catch (e) { setError(e.message); }
  };

  const gps = () => {
    setError("");
    if (!navigator.geolocation) return setError("This browser can't share your location. Type your city instead.");
    navigator.geolocation.getCurrentPosition(
      p => setLoc(l => ({ ...l, latitude: p.coords.latitude.toFixed(5), longitude: p.coords.longitude.toFixed(5) })),
      () => setError("Couldn't get your location — allow it in the browser, or type your city and press Find city."),
      { timeout: 15000 });
  };
  const findCity = async () => {
    if (!loc.city.trim()) return;
    setBusy(true); setError("");
    try { const g = await api(`/doctor/geocode?q=${encodeURIComponent(loc.city.trim() + (loc.clinic_address ? ", " + loc.clinic_address : ""))}`); setLoc(l => ({ ...l, latitude: g.lat.toFixed(5), longitude: g.lon.toFixed(5) })); }
    catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const saveLoc = async (e) => {
    e.preventDefault(); setError(""); setMsg("");
    try {
      await api("/doctor/me/location", { method: "PUT", body: { clinic_name: loc.clinic_name || null, clinic_address: loc.clinic_address || null, city: loc.city || null, latitude: Number(loc.latitude), longitude: Number(loc.longitude) } });
      setMsg("Practice location saved — patients nearby can now find and book you.");
    } catch (err) { setError(err.message); }
  };
  const set = (k) => (e) => setLoc({ ...loc, [k]: e.target.value });

  const pending = (rows || []).filter(r => r.status === "requested");
  const upcoming = (rows || []).filter(r => r.status === "confirmed");
  const past = (rows || []).filter(r => ["completed", "declined", "cancelled"].includes(r.status));
  const row = (r) => <div key={r.id} style={{ padding: "10px 8px", borderTop: "1px solid #eef2f2" }}>
    <div style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
      <div style={{ flex: 1, minWidth: 220 }}>
        <b>{r.patient_name}</b> <span className={"pill " + apptPill(r.status)}>{apptLabel(r.status)}</span>
        <div className="small">{fmtSlot(r.scheduled_time)} · {r.mode === "video" ? "📹 Video call" : "🏥 In person"} · <span style={{ cursor: "pointer", textDecoration: "underline" }} onClick={() => navigate("case", { caseId: r.case_id })}>Case {caseNo(r.case_id)}</span></div>
        {r.doctor_note && <div className="small">Note: {r.doctor_note}</div>}
      </div>
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
        {r.status === "requested" && <>
          <button className="btn btn-primary" onClick={() => respond(r.id, { action: "confirm" })}>✓ Confirm</button>
          <button className="btn btn-outline" onClick={() => { setMoving(moving === r.id ? null : r.id); setSlot(""); }}>Reschedule</button>
          <button className="btn btn-danger" onClick={() => respond(r.id, { action: "decline" })}>Decline</button></>}
        {r.status === "confirmed" && <>
          {r.join_url && <a className="btn btn-primary" href={r.join_url} target="_blank" rel="noopener noreferrer">📹 Join video call</a>}
          <button className="btn btn-outline" onClick={() => { setMoving(moving === r.id ? null : r.id); setSlot(""); }}>Reschedule</button>
          <button className="btn" onClick={() => respond(r.id, { action: "complete" })}>Mark done</button></>}
      </div>
    </div>
    {moving === r.id && <div style={{ background: "#f6faf9", borderRadius: 8, padding: 12, marginTop: 8 }}>
      <label className="form-label">Move to</label>
      <SlotPicker path="/doctor/slots" value={slot} onChange={setSlot} />
      <button className="btn btn-primary" style={{ marginTop: 8 }} disabled={!slot} onClick={() => respond(r.id, { action: "reschedule", scheduled_time: slot })}>{slot ? `Reschedule to ${fmtSlot(slot)}` : "Choose a time"}</button>
    </div>}
  </div>;

  return <div className="doctor-layout">
    <Sidebar active="appointments" navigate={navigate} user={user} />
    <main className="doctor-content">
      <BackButton back={back} canBack={canBack} />
      <h1 className="page-title">Appointments</h1>
      <div className="subtitle">Consultation requests from patients, and where you practise.</div>
      {error && <div className="notice" role="alert" style={{ marginTop: 10 }}>{error}</div>}
      {msg && <div className="notice" style={{ marginTop: 10, background: "var(--mint)", color: "var(--teal-800)" }}>{msg}</div>}

      <section className="card mt-16" style={{ padding: 14 }}>
        <b>Waiting for you · {pending.length}</b>
        {rows && pending.length === 0 && <div className="small" style={{ padding: 8 }}>No new requests.</div>}
        {pending.map(row)}
      </section>
      <section className="card mt-16" style={{ padding: 14 }}>
        <b>Confirmed · {upcoming.length}</b>
        {rows && upcoming.length === 0 && <div className="small" style={{ padding: 8 }}>Nothing scheduled.</div>}
        {upcoming.map(row)}
      </section>
      {past.length > 0 && <section className="card mt-16" style={{ padding: 14 }}><b>History · {past.length}</b>{past.map(row)}</section>}

      <form className="card mt-16" style={{ padding: 14 }} onSubmit={saveLoc}>
        <b>📍 My practice location</b>
        <div className="small" style={{ margin: "4px 0 10px" }}>Patients searching “nearby thalassemia doctors” see you only if you set this. The location is your clinic's, not your home.</div>
        <div className="fields">
          <div><label className="form-label">Clinic / hospital name</label><input className="input" value={loc.clinic_name} onChange={set("clinic_name")} /></div>
          <div><label className="form-label">Address</label><input className="input" value={loc.clinic_address} onChange={set("clinic_address")} /></div>
          <div><label className="form-label">City</label>
            <div style={{ display: "flex", gap: 6 }}><input className="input" value={loc.city} onChange={set("city")} /><button type="button" className="btn" disabled={busy || !loc.city.trim()} onClick={findCity}>Find city</button></div></div>
          <div><label className="form-label">Latitude / Longitude</label>
            <div style={{ display: "flex", gap: 6 }}><input className="input" type="number" step="any" required value={loc.latitude} onChange={set("latitude")} /><input className="input" type="number" step="any" required value={loc.longitude} onChange={set("longitude")} /></div></div>
        </div>
        <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
          <button type="button" className="btn" onClick={gps}>📍 Use my current location</button>
          <button className="btn btn-primary">Save location</button>
        </div>
      </form>
    </main>
    <BottomNav page="appointments" navigate={navigate} user={user} logout={logout} />
  </div>;
}
