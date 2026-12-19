import React from "react";
import { useRequests } from "./useRequests";

const ITEMS = {
  patient: [["patient", "My Screenings"]],
  doctor: [["queue", "Case Queue"], ["archive", "Archive"], ["appointments", "Appointments"]],
  admin: [["admin", "Users & Doctors"]],
};

export default function BottomNav({ page, navigate, user, logout }) {
  const waiting = useRequests(user?.role === "doctor").requested;
  return <div className="bottom-nav">
    {(ITEMS[user?.role] || []).map(([key, label]) => <button key={key} className={page === key ? "active" : ""} onClick={() => navigate(key)}>{label}{key === "appointments" && waiting > 0 ? ` (${waiting})` : ""}</button>)}
    {logout && <button onClick={logout}>Log out</button>}
  </div>;
}
