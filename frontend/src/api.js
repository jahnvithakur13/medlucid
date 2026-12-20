const BASE = import.meta.env.VITE_API_URL || "";
const TOKEN_KEY = "medlucidToken";

let onUnauthorized = () => {};
export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn; };
export const setToken = (token) => token ? localStorage.setItem(TOKEN_KEY, token) : localStorage.removeItem(TOKEN_KEY);

function errorMessage(body, status) {
  const detail = body?.detail;
  if (Array.isArray(detail)) return detail.map((d) => `${d.loc?.slice(-1)[0] ?? "field"}: ${d.msg.replace(/^Value error, /, "")}`).join("; ");
  return detail || `Request failed (${status})`;
}

export async function api(path, { method = "GET", body } = {}) {
  const token = localStorage.getItem(TOKEN_KEY);
  const res = await fetch(BASE + path, {
    method,
    headers: {
      ...(body !== undefined && { "Content-Type": "application/json" }),
      ...(token && { Authorization: `Bearer ${token}` }),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => null);
  if (res.status === 401 && token) onUnauthorized();
  if (!res.ok) throw new Error(errorMessage(data, res.status));
  return data;
}

export async function apiUpload(path, file, fields = {}) {
  const token = localStorage.getItem(TOKEN_KEY);
  const form = new FormData();
  form.append("file", file);
  Object.entries(fields).forEach(([k, v]) => form.append(k, v));
  const res = await fetch(BASE + path, { method: "POST", headers: token ? { Authorization: `Bearer ${token}` } : {}, body: form });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error(errorMessage(data, res.status));
  return data;
}

// <img> tags cannot send the login token, so fetch the image and hand back a temporary blob URL.
export async function apiImage(path) {
  const token = localStorage.getItem(TOKEN_KEY);
  const res = await fetch(BASE + path, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new Error("Image unavailable");
  return URL.createObjectURL(await res.blob());
}

export const CLASSES = ["Normal", "Minor", "Intermedia", "Major"];
export const displayClass = (c) => (c === "Minor" ? "Trait / Minor" : c || "—");
export const pillClass = (c) =>
  ({ Normal: "pill-normal", Minor: "pill-trait", Intermedia: "pill-inter", Major: "pill-major" }[c] || "pill-referred");
export const statusPill = (s) =>
  ({ confirmed: "pill-approved", referred: "pill-referred" }[s] || "pill-pending");
export const statusLabel = (s) =>
  ({ uploaded: "Awaiting doctor", predicted: "Awaiting doctor", under_review: "Under review", referred: "Referred", confirmed: "Doctor confirmed" }[s] || s);
export const caseNo = (id) => "#" + String(id).padStart(4, "0");
export const fmtDate = (d) => new Date(d).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
export const fmt = (v) => (v === null || v === undefined ? "—" : v);
export const pct = (v) => (v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`);
export const initials = (name) => (name || "?").replace(/^Dr\.?\s*/i, "").split(/\s+/).map((x) => x[0]).slice(0, 2).join("").toUpperCase();

// Appointment times are clinic wall-clock times (IST) sent without a timezone; format them without any conversion.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
export function slotParts(iso) {
  const [d, t] = String(iso).split("T");
  const [y, m, day] = d.split("-").map(Number);
  const [hh, mm] = t.split(":").map(Number);
  const h12 = hh % 12 || 12;
  return { date: d, day: `${DAYS[new Date(y, m - 1, day).getDay()]} ${day} ${MONTHS[m - 1]}`, time: `${h12}:${String(mm).padStart(2, "0")} ${hh < 12 ? "AM" : "PM"}` };
}
export const fmtSlot = (iso) => { const p = slotParts(iso); return `${p.day}, ${p.time} IST`; };
export const apptLabel = (s) => ({ requested: "Waiting for doctor", confirmed: "Confirmed", declined: "Declined", cancelled: "Cancelled", completed: "Completed" }[s] || s);
export const apptPill = (s) => ({ confirmed: "pill-approved", completed: "pill-approved", requested: "pill-pending", declined: "pill-major", cancelled: "pill-referred" }[s] || "pill-referred");

// Fetch a protected file (image / PDF) with the login token and return the Blob.
export async function apiBlob(path) {
  const token = localStorage.getItem(TOKEN_KEY);
  const res = await fetch(BASE + path, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new Error("Document unavailable");
  return res.blob();
}
