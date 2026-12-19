import { useEffect, useState } from "react";
import { api } from "../api";

// Shared poller: how many consultation requests are waiting for this doctor (refreshes every 15 s).
let state = { requested: 0, video_requested: 0 };
const listeners = new Set();
let timer = null;
const refresh = () => api("/doctor/appointments/summary").then(s => {
  const changed = s.requested !== state.requested;
  state = s; listeners.forEach(l => l(s));
  document.title = (s.requested ? `(${s.requested}) ` : "") + "MedLucid";
  return changed;
}).catch(() => {});

export function useRequests(enabled = true) {
  const [s, setS] = useState(state);
  useEffect(() => {
    if (!enabled) return;
    listeners.add(setS);
    refresh();
    if (!timer) timer = setInterval(refresh, 15000);
    return () => { listeners.delete(setS); if (!listeners.size) { clearInterval(timer); timer = null; document.title = "MedLucid"; } };
  }, [enabled]);
  return s;
}
export const refreshRequests = refresh;
