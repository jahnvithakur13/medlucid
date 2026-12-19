import React, { useState } from "react";
import { api } from "../api";
import BookConsult from "./BookConsult";

const KINDS = ["All", "Hospital", "Clinic", "Doctor"];
const RADII = [2, 5, 10, 25];

// Finds hospitals / clinics / doctors near the patient. GPS needs the browser's permission; a city or PIN works as a fallback.
export default function NearbyCare({ cases = [], selectedCaseId, onBooked }) {
  const [doctors, setDoctors] = useState(null);
  const [booking, setBooking] = useState(null);
  const [places, setPlaces] = useState(null);
  const [where, setWhere] = useState("");
  const [place, setPlace] = useState("");
  const [radius, setRadius] = useState(5);
  const [kind, setKind] = useState("All");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [coords, setCoords] = useState(null);

  const search = async (lat, lon, label, r = radius) => {
    setBusy(true); setError(""); setCoords({ lat, lon, label });
    try {
      const [mine, osm] = await Promise.allSettled([
        api(`/patient/doctors/nearby?lat=${lat}&lon=${lon}&radius_km=${r}`),
        api("/patient/nearby", { method: "POST", body: { lat, lon, radius_km: r } }),
      ]);
      setDoctors(mine.status === "fulfilled" ? mine.value.doctors : []);
      if (osm.status === "fulfilled") setPlaces(osm.value.places);
      else { setPlaces([]); if (mine.status !== "fulfilled") throw osm.reason; }
      setWhere(label); setBooking(null);
    } catch (e) { setError(e.message); setPlaces(null); setDoctors(null); }
    finally { setBusy(false); }
  };

  const useGps = () => {
    setError("");
    if (!navigator.geolocation) return setError("This browser can't share your location. Type a city or PIN instead.");
    setBusy(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => search(pos.coords.latitude, pos.coords.longitude, "your current location"),
      (err) => { setBusy(false); setError(err.code === 1 ? "Location permission was denied. Allow it in the browser, or type a city / PIN below." : "Couldn't get your location. Type a city or PIN below."); },
      { enableHighAccuracy: false, timeout: 15000, maximumAge: 300000 });
  };

  const byPlace = async (e) => {
    e.preventDefault();
    if (!place.trim()) return;
    setBusy(true); setError("");
    try {
      const g = await api(`/patient/geocode?q=${encodeURIComponent(place.trim())}`);
      await search(g.lat, g.lon, g.label.split(",").slice(0, 2).join(","));
    } catch (e2) { setError(e2.message); setBusy(false); }
  };

  const shown = (places || []).filter(p => kind === "All" || p.kind === kind);
  return <section className="mt-16" id="nearby-care">
    <h3 style={{ fontSize: 16 }}>📍 Thalassemia / hematology care near you</h3>
    <div className="card mt-16" style={{ padding: 14 }}>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        <button type="button" className="btn btn-primary" disabled={busy} onClick={useGps}>📍 Use my location</button>
        <span className="small">or</span>
        <form onSubmit={byPlace} style={{ display: "flex", gap: 6, flex: 1, minWidth: 220 }}>
          <input className="input" placeholder="City or PIN code, e.g. Ghaziabad" value={place} onChange={e => setPlace(e.target.value)} />
          <button className="btn" disabled={busy || !place.trim()}>Search</button>
        </form>
        <select className="input" style={{ width: "auto" }} value={radius} onChange={e => { const r = Number(e.target.value); setRadius(r); if (coords) search(coords.lat, coords.lon, coords.label, r); }} aria-label="Search radius">
          {RADII.map(r => <option key={r} value={r}>within {r} km</option>)}
        </select>
      </div>
      <div className="small" style={{ marginTop: 6 }}>Your browser asks permission before sharing GPS. Your location is only used for this search and is not saved. Only thalassemia / hematology doctors are shown. OpenStreetMap places are often incomplete — call to confirm before you travel.</div>
      {busy && <div className="small" style={{ marginTop: 8 }}>⏳ Searching nearby…</div>}
      {error && <div className="notice" role="alert" style={{ marginTop: 8 }}>{error}</div>}
      {doctors && !busy && <div style={{ marginTop: 12 }}>
        <b style={{ fontSize: 11 }}>MedLucid verified thalassemia / hematology doctors — book here</b>
        {doctors.length === 0 && <div className="small" style={{ padding: "6px 0" }}>No MedLucid doctor has set a practice location within this distance. Try a larger distance.</div>}
        {doctors.map(d => <div key={d.user_id} style={{ padding: "8px 2px", borderTop: "1px solid #eef2f2" }}>
          <div style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
            <div style={{ minWidth: 200, flex: 1 }}>
              <b>{d.full_name}</b> <span className="pill pill-approved">✓ NMC verified</span> <span className="pill pill-normal">{d.specialty}</span>
              <div className="small">{[d.clinic_name, d.clinic_address].filter(Boolean).join(" · ") || d.city}</div>
            </div>
            <div style={{ textAlign: "right" }}>
              <b>{d.distance_km} km</b><br />
              <a className="small" target="_blank" rel="noopener noreferrer" href={`https://www.google.com/maps/dir/?api=1&destination=${d.lat},${d.lon}`}>Directions ↗</a>
            </div>
          </div>
          <button type="button" className="btn btn-primary" style={{ marginTop: 6 }} onClick={() => setBooking(booking === d.user_id ? null : d.user_id)}>📅 Book consultation</button>
          {booking === d.user_id && <BookConsult doctor={d} cases={cases} defaultCaseId={selectedCaseId} onBooked={onBooked} onClose={() => setBooking(null)} />}
        </div>)}
      </div>}
      {places && !busy && <>
        <b style={{ fontSize: 11, display: "block", marginTop: 14 }}>Other thalassemia places from OpenStreetMap — call or visit (not bookable here)</b>
        <div className="filters" style={{ marginTop: 10 }}>
          {KINDS.map(k => <button type="button" key={k} className={"filter-btn " + (kind === k ? "active" : "")} onClick={() => setKind(k)}>{k}</button>)}
          <span style={{ marginLeft: "auto", fontSize: 8, color: "#8a969b" }}>{shown.length} found near {where}</span>
        </div>
        {shown.length === 0 && <div className="small" style={{ padding: 8, lineHeight: 1.5 }}>No thalassemia or hematology listing found within this distance. Free map data rarely lists specialists, so this does not mean none exist — try a larger distance, or request a review from a verified MedLucid doctor above.</div>}
        {shown.map((p, i) => <div key={i} style={{ display: "flex", justifyContent: "space-between", gap: 10, padding: "8px 2px", borderTop: "1px solid #eef2f2", flexWrap: "wrap" }}>
          <div style={{ minWidth: 200, flex: 1 }}>
            <b>{p.name}</b> <span className="pill pill-normal">{p.kind}</span>
            <div className="small">{[p.speciality, p.address].filter(Boolean).join(" · ") || "Address not listed"}</div>
            {(p.phone || p.opening_hours) && <div className="small">{p.phone ? `☎ ${p.phone}` : ""}{p.phone && p.opening_hours ? " · " : ""}{p.opening_hours ? `🕒 ${p.opening_hours}` : ""}</div>}
          </div>
          <div style={{ textAlign: "right" }}>
            <b>{p.distance_km} km</b><br />
            {p.phone && <><a className="small" href={`tel:${p.phone.split(/[;,]/)[0].replace(/\s+/g, "")}`}>Call ☎</a><br /></>}
            <a className="small" target="_blank" rel="noopener noreferrer" href={`https://www.google.com/maps/dir/?api=1&destination=${p.lat},${p.lon}`}>Directions ↗</a>
          </div>
        </div>)}
      </>}
    </div>
  </section>;
}
