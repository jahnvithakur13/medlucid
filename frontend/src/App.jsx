import React, { useEffect, useRef, useState } from "react";
import Login from "./pages/Login";
import Patient from "./pages/Patient";
import Queue from "./pages/Queue";
import CaseDetail from "./pages/CaseDetail";
import Admin from "./pages/Admin";
import Archive from "./pages/Archive";
import Appointments from "./pages/Appointments";
import DoctorVerification from "./pages/DoctorVerification";
import Logo from "./components/Logo";
import ChatWidget from "./components/ChatWidget";
import ClinixWidget from "./components/ClinixWidget";
import { setToken, setUnauthorizedHandler } from "./api";

const routes = { patient: Patient, queue: Queue, case: CaseDetail, admin: Admin, archive: Archive, appointments: Appointments };
const allowed = { patient: ["patient"], doctor: ["queue", "case", "archive", "appointments"], admin: ["admin"] };
const home = { patient: "patient", doctor: "queue", admin: "admin" };

function load(key) {
  try { return JSON.parse(localStorage.getItem(key)); } catch { return null; }
}

function PendingDoctor({ user, logout }) {
  const rejected = user.doctor_status === "rejected";
  return <div className="login-page">
    <section className="login-left">
      <div className="login-brand"><Logo size={44} textSize={24} /></div>
      <div className="login-hero"><h1>{rejected ? "Access revoked." : "Registry check failing."}</h1></div>
    </section>
    <section className="login-right"><div className="login-box">
      <div className="eyebrow">DOCTOR ACCOUNT · {user.doctor_status?.toUpperCase()}</div>
      <h2>{user.name}</h2>
      <p className="login-sub">
        {rejected
          ? "An administrator revoked this account's doctor access. Contact the MedLucid admin if this is a mistake."
          : "Your NMC registration could not be confirmed in the registry right now (it may be inactive, or the registry is unreachable). Try again later or contact the admin."}
      </p>
      <button className="btn btn-outline" style={{ width: "100%", marginTop: 16 }} onClick={logout}>Log out</button>
    </div></section>
  </div>;
}

export default function App() {
  const [user, setUser] = useState(() => load("medlucidUser"));
  const [view, setView] = useState(() => load("medlucidView") || {});
  const [stack, setStack] = useState([]); // screens visited before this one, for the Back button
  const backRef = useRef(() => {});

  const logout = () => {
    setToken(null);
    localStorage.removeItem("medlucidUser");
    localStorage.removeItem("medlucidView");
    setUser(null);
    setView({});
    setStack([]);
  };
  useEffect(() => setUnauthorizedHandler(logout), []);

  const show = (next) => {
    setView(next);
    localStorage.setItem("medlucidView", JSON.stringify(next));
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const navigate = (page, params = {}) => {
    setStack((s) => [...s, view]);
    window.history.pushState({ medlucid: true }, "");  // so the browser's Back button works too
    show({ page, ...params });
  };
  const back = () => {
    if (!stack.length) return;
    show(stack[stack.length - 1]);
    setStack((s) => s.slice(0, -1));
  };
  backRef.current = back;
  useEffect(() => {
    const onPop = () => backRef.current();
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const login = (auth) => {
    setToken(auth.access_token);
    const clean = {
      id: auth.user_id,
      email: auth.email,
      name: auth.full_name,
      role: auth.role,
      doctor_status: auth.doctor_status,
    };
    setUser(clean);
    localStorage.setItem("medlucidUser", JSON.stringify(clean));
    setStack([]);
    show({ page: home[clean.role] });
  };

  if (!user) return <Login onLogin={login} />;
  if (user.role === "doctor" && user.doctor_status === "pending")
    return <DoctorVerification user={user} logout={logout} onVerified={() => { const u = { ...user, doctor_status: "verified" }; setUser(u); localStorage.setItem("medlucidUser", JSON.stringify(u)); }} />;
  if (user.role === "doctor" && user.doctor_status !== "verified") return <PendingDoctor user={user} logout={logout} />;

  const page = allowed[user.role]?.includes(view.page) ? view.page : home[user.role];
  const Page = routes[page];
  return <>
    <Page user={user} navigate={navigate} logout={logout} caseId={view.caseId} tab={view.tab} preset={view.preset} back={back} canBack={stack.length > 0} />
    {user.role === "patient" && <ChatWidget user={user} />}
    {(user.role === "admin" || user.role === "doctor") && <ClinixWidget user={user} navigate={navigate} />}
  </>;
}
