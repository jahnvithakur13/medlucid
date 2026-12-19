import React, { useEffect, useState } from "react";
import { api, initials } from "../api";
import Logo from "./Logo";
import About from "./About";
import { useRequests } from "./useRequests";

export default function Sidebar({ active, navigate, user }) {
  const doctor = user?.role === "doctor";
  const [me, setMe] = useState(null);
  const [about, setAbout] = useState(false);
  const waiting = useRequests(doctor).requested;
  useEffect(() => { if (doctor) api("/doctor/me").then(setMe).catch(() => {}); }, [doctor]);

  const items = {
    doctor: [["queue", "▣ Case Queue"], ["archive", "☰ Case Archive"], ["appointments", "📅 Appointments"]],
    admin: [["admin", "▣ Users & Doctors"]],
  }[user?.role] || [["patient", "▣ My Screenings"]];
  return <aside className={doctor ? "doctor-side" : "sidebar"}>
    <div className="brand" style={{ marginBottom: 25 }}><Logo size={30} textSize={16} /></div>
    <div className="section-title">Navigation</div>
    {items.map(([key, label]) => <div key={key} className={"nav-item " + (active === key ? "active" : "")} onClick={() => navigate(key)}>{label}{key === "appointments" && waiting > 0 && <span className="nav-badge">{waiting}</span>}</div>)}
    {doctor && <div className="nav-item" onClick={() => setAbout(true)}>ℹ️ About MedLucid</div>}
    {doctor && active === "case" && <div className="nav-item active">◉ Case Detail</div>}
    {doctor && <div style={{ marginTop: 28, fontSize: 9, lineHeight: 1.5 }}>
      <div className="avatar" style={{ marginBottom: 7 }}>{initials(user.name)}</div>
      <b>{user.name}</b><br /><span style={{ opacity: .65 }}>{me?.nmc_registration_number || "NMC verified"}</span>
    </div>}
    {about && <About onClose={() => setAbout(false)} />}
  </aside>;
}
