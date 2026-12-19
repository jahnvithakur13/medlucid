import React, { useEffect, useState } from "react";
import BrandBar from "../components/BrandBar";
import BottomNav from "../components/BottomNav";
import { ActivityTab, CaseDrawer, CasesTab, ChatsTab, Overview } from "../components/AdminPanels";
import AdminPeople from "./AdminPeople";
import BackButton from "../components/BackButton";

const TABS = [["overview", "📊 Overview"], ["activity", "🕘 Activity history"], ["chats", "💬 Bot chats"], ["cases", "🧪 Cases"], ["people", "👥 Users & doctors"]];

export default function Admin({ user, navigate, logout, back, canBack, tab: viewTab, preset: viewPreset }) {
  const tab = viewTab || "overview";
  const preset = viewPreset || {};          // filter handed over by a clicked tile
  const [openId, setOpenId] = useState(null);
  const pick = (t, p = {}) => navigate("admin", { tab: t, preset: p });   // tabs are screens in the Back history
  useEffect(() => {  // Clinix (admin) asks the dashboard to open a case
    const h = (e) => setOpenId(e.detail);
    window.addEventListener("medlucid:open-case", h);
    return () => window.removeEventListener("medlucid:open-case", h);
  }, []);
  return <div className="admin-page"><BrandBar user={user} logout={logout} admin />
    <main className="admin-content">
      <BackButton back={() => (openId ? setOpenId(null) : back())} canBack={canBack || !!openId} />
      <div className="admin-tabs" role="tablist">
        {TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={"admin-tab" + (tab === k ? " active" : "")} onClick={() => pick(k)}>{l}</button>)}
      </div>
      {tab === "overview" && <Overview go={pick} />}
      {tab === "activity" && <ActivityTab key={JSON.stringify(preset)} openCase={setOpenId} preset={preset} />}
      {tab === "chats" && <ChatsTab key={JSON.stringify(preset)} preset={preset} />}
      {tab === "cases" && <CasesTab key={JSON.stringify(preset)} openCase={setOpenId} preset={preset} />}
      {tab === "people" && <AdminPeople key={JSON.stringify(preset)} initialTab={preset.users} />}
    </main>
    {openId && <CaseDrawer id={openId} onClose={() => setOpenId(null)} />}
    <BottomNav page="admin" navigate={navigate} user={user} logout={logout} />
  </div>;
}
