import React from "react";
import { initials } from "../api";
import Logo from "./Logo";
import About from "./About";

const ROLE = { patient: "Patient", doctor: "Doctor", admin: "Admin" };

export default function BrandBar({ user, logout, admin = false }) {
  const [about, setAbout] = React.useState(false);
  return <header className="topbar">
    <div>
      <div className="brand"><Logo size={40} textSize={22} /></div>
      {admin && <div style={{ fontSize: 8, color: "#9bc0c5", marginLeft: 50 }}>ADMIN · DASHBOARD</div>}
    </div>
    <div className="user-chip"><button type="button" className="about-link" onClick={() => setAbout(true)}>ℹ About</button><span style={{ fontSize: 9, opacity: .7 }}>{ROLE[user?.role] || user?.role} · {user?.email}</span><div className="avatar">{initials(user?.name)}</div><button className="btn" style={{ padding: "7px 11px", background: "transparent", color: "#fff", borderColor: "#78979c", fontSize: 8 }} onClick={logout}>Log out</button></div>
  {about && <About onClose={() => setAbout(false)} />}</header>;
}
