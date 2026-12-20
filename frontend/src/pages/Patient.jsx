import React, { useEffect, useState } from "react";
import Sidebar from "../components/Sidebar";
import BrandBar from "../components/BrandBar";
import BottomNav from "../components/BottomNav";
import BackButton from "../components/BackButton";
import NearbyCare from "../components/NearbyCare";
import { api, apiImage, apiUpload, apptLabel, apptPill, caseNo, displayClass, fmt, fmtDate, fmtSlot, pillClass, statusLabel, statusPill } from "../api";

function greeting() {
  const h = new Date().getHours();
  if (h < 12) return "Good morning";
  if (h < 17) return "Good afternoon";
  if (h < 21) return "Good evening";
  return "Good night";
}

// Only the report image is mandatory. The automatic normal/abnormal check needs Hb, MCV, MCH and age.
const FIELDS = [
  ["cbc_hb", "Hemoglobin g/dL"],
  ["cbc_mcv", "MCV fL"],
  ["cbc_mch", "MCH pg"],
  ["age", "Age years"],
  ["cbc_hba2", "HbA2 %"],
  ["cbc_hbf", "HbF %"],
  ["cbc_rdw", "RDW-CV %"],
  ["weight_kg", "Weight kg"],
];
const BLOOD_TYPES = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"];
const EMPTY = { cbc_hb: "", cbc_mcv: "", cbc_mch: "", age: "", cbc_hba2: "", cbc_hbf: "", cbc_rdw: "", weight_kg: "", blood_type: "", bp_systolic: "", bp_diastolic: "", region: "", family_history_text: "" };
const SAMPLE = { cbc_hb: "11.2", cbc_mcv: "66", cbc_mch: "21", age: "34", cbc_hba2: "5.1", cbc_hbf: "0.8", cbc_rdw: "16.2", weight_kg: "62", blood_type: "B+", bp_systolic: "118", bp_diastolic: "76", region: "Rural", family_history_text: "" };

const SCREEN = {
  normal: { title: "Normal", pill: "pill-normal", text: "Your report values look normal on automated screening. This is not a diagnosis — if you have symptoms or concerns, please consult a doctor." },
  abnormal: { title: "Abnormal", pill: "pill-major", text: "Your report values look abnormal on automated screening. Please consult a doctor for confirmation — request a review below." },
  incomplete: { title: "Not enough values", pill: "", text: "Hb, MCV, MCH and age are needed for the automatic check. Your image was saved — please request a doctor review." },
};

const MESSAGE = {
  Normal: "Your values do not show a thalassemia pattern according to the model.",
  Minor: <>Your result suggests a <b>Thalassemia Trait</b> — this is a carrier status, not the disease itself.</>,
  Intermedia: <>Your result suggests <b>Thalassemia Intermedia</b>. Please have a hematologist review it soon.</>,
  Major: <>Your result suggests <b>Thalassemia Major</b>. Please book a specialist review as a priority.</>,
};

export default function Patient({ user, navigate, logout, back, canBack }) {
  const [form, setForm] = useState(EMPTY);
  const [familyHistory, setFamilyHistory] = useState(false);
  const [cases, setCases] = useState([]);
  const [selected, setSelected] = useState(null);
  const [doctors, setDoctors] = useState([]);
  const [doctorId, setDoctorId] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [file, setFile] = useState(null);
  const [reading, setReading] = useState(false);
  const [kind, setKind] = useState("report");   // "report": read the values; "smear": analysed by the cell-shape model for the doctor
  const [fillNote, setFillNote] = useState("");
  const [appts, setAppts] = useState([]);
  const loadAppts = () => api("/patient/appointments").then(setAppts).catch(() => {});
  const cancelAppt = async (id) => { try { await api(`/patient/appointments/${id}/cancel`, { method: "POST" }); loadAppts(); } catch (e) { setError(e.message); } };
  const [imgUrl, setImgUrl] = useState(null);
  const [updates, setUpdates] = useState([]);
  const [note, setNote] = useState("");

  const refresh = async (selectId) => {
    const list = await api("/patient/cases");
    setCases(list);
    setSelected(list.find(c => c.id === selectId) || list[0] || null);
  };
  useEffect(() => {
    refresh().catch(e => setError(e.message));
    api("/patient/doctors").then(setDoctors).catch(() => {});
    loadAppts();
  }, []);

  useEffect(() => {  // load this case's follow-ups and (if any) its image whenever the selection changes
    let url = null, alive = true;
    setUpdates([]); setImgUrl(null);
    if (selected) {
      api(`/patient/cases/${selected.id}/updates`).then(u => alive && setUpdates(u)).catch(() => {});
      if (selected.has_smear) apiImage(`/patient/cases/${selected.id}/smear`).then(u => { url = u; alive ? setImgUrl(u) : URL.revokeObjectURL(u); }).catch(() => {});
    }
    return () => { alive = false; if (url) URL.revokeObjectURL(url); };
  }, [selected?.id, selected?.has_smear]);

  const pickFile = async (e) => {
    const f = e.target.files?.[0];
    setError(""); setFillNote("");
    if (!f) return setFile(null);
    if (!["image/png", "image/jpeg"].includes(f.type)) { e.target.value = ""; return setError("Please choose a PNG or JPEG image."); }
    if (f.size > 5 * 1024 * 1024) { e.target.value = ""; return setError("Image is too large (max 5 MB)."); }
    setFile(f);
    if (kind === "smear") return setFillNote("Blood-smear photo: it will be analysed for your doctor. You can type any lab values you have.");
    setReading(true);  // read the values off the report and pre-fill the form
    try {
      const { values } = await apiUpload("/patient/report/extract", f);
      const keys = Object.keys(values || {});
      if (keys.length) {
        setForm(prev => ({ ...prev, ...Object.fromEntries(keys.map(k => [k, String(values[k])])) }));
        setFillNote(`Filled ${keys.length} field(s) from your report. Please check them before submitting — automatic reading can make mistakes.`);
      } else { setKind("smear"); setFillNote("No lab values found, so this is treated as a blood-smear photo and will be analysed for your doctor. If it is a lab report, switch to “Lab report” below and type the values."); }
    } catch (err) { setFillNote(err.message); }
    finally { setReading(false); }
  };

  const sendNote = async () => {
    if (!selected || !note.trim()) return;
    setError(""); setMessage("");
    try {
      await api("/patient/status-updates", { method: "POST", body: { case_id: selected.id, update_text: note.trim() } });
      setNote(""); setMessage("Follow-up sent to your doctor.");
      setUpdates(await api(`/patient/cases/${selected.id}/updates`));
    } catch (err) { setError(err.message); }
  };

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const num = (v) => (v === "" ? null : Number(v));

  const submit = async (e) => {
    e.preventDefault();
    setError(""); setMessage("");
    if (!file) return setError("Please attach your report image — it is required.");
    setBusy(true);
    try {
      const created = await api("/patient/cases", { method: "POST", body: {
        age: num(form.age), cbc_hb: num(form.cbc_hb), cbc_mcv: num(form.cbc_mcv), cbc_mch: num(form.cbc_mch),
        cbc_hba2: num(form.cbc_hba2), cbc_hbf: num(form.cbc_hbf), cbc_rdw: num(form.cbc_rdw), region: form.region || null,
        weight_kg: num(form.weight_kg), blood_type: form.blood_type || null,
        bp_systolic: num(form.bp_systolic), bp_diastolic: num(form.bp_diastolic),
        family_history_text: familyHistory ? (form.family_history_text || "Family history of thalassemia reported") : null,
      } });
      try {
        const r = await apiUpload(`/patient/cases/${created.id}/smear`, file, { kind });
        setMessage(r.analysed ? "Smear photo received — your doctor will see the cell analysis." : (r.note || ""));
      } catch (err) { setError(`Your values were saved, but the image could not be uploaded: ${err.message}`); }
      setFile(null);
      document.getElementById("smear-input") && (document.getElementById("smear-input").value = "");
      await refresh(created.id);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const newScreening = () => {
    setForm(EMPTY); setFamilyHistory(false); setError(""); setMessage(""); setFillNote("");
    setFile(null); setSelected(null); setKind("report");
    const input = document.getElementById("smear-input"); if (input) input.value = "";
    document.getElementById("new-screening")?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const book = async () => {
    if (!selected || !doctorId) return;
    setError(""); setMessage("");
    try {
      await api("/patient/appointments", { method: "POST", body: { case_id: selected.id, doctor_id: Number(doctorId) } });
      setMessage("Review requested — the doctor will see this case in their queue.");
      await refresh(selected.id);
    } catch (err) { setError(err.message); }
  };

  const name = (user.name || "Patient").split(" ")[0];
  return <div className="app-shell">
    <BrandBar user={user} logout={logout} />
    <div className="page-layout">
      <Sidebar active="patient" navigate={navigate} user={user} />
      <main className="content">
        <BackButton back={back} canBack={canBack} />
        <div className="patient-head">
          <div><h1>{greeting()}, {name}</h1><div className="subtitle">Upload your report image — the values are filled in automatically. Check them, then submit.</div></div>
          <div className="actions">
            <button type="button" className="btn" onClick={() => document.getElementById("my-results")?.scrollIntoView({ behavior: "smooth" })}>▣ My Results</button>
            <button type="button" className="btn btn-danger" onClick={newScreening}>+ New Screening</button>
          </div>
        </div>
        <div className="grid-2">
          <form className="card report-card" id="new-screening" onSubmit={submit}>
            <div className="card-title"><span className="icon-box">⌁</span> CBC / HbA2 Report
              <button type="button" className="btn btn-outline" style={{ marginLeft: "auto", padding: "4px 8px", fontSize: 8 }} onClick={() => setForm(SAMPLE)}>Fill sample</button>
            </div>
            <div className="fields">
              {FIELDS.map(([key, label]) => <div key={key}>
                <label className="form-label">{label}</label>
                <input className="input" type="number" step="any" value={form[key]} onChange={set(key)} />
              </div>)}
              <div>
                <label className="form-label">Blood type</label>
                <select className="input" value={form.blood_type} onChange={set("blood_type")}>
                  <option value="">Not sure</option>{BLOOD_TYPES.map(t => <option key={t}>{t}</option>)}
                </select>
              </div>
              <div>
                <label className="form-label">Blood pressure mmHg</label>
                <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                  <input className="input" type="number" placeholder="Systolic" value={form.bp_systolic} onChange={set("bp_systolic")} />
                  <span>/</span>
                  <input className="input" type="number" placeholder="Diastolic" value={form.bp_diastolic} onChange={set("bp_diastolic")} />
                </div>
              </div>
              <div>
                <label className="form-label">Region</label>
                <select className="input" value={form.region} onChange={set("region")}>
                  <option value="">Prefer not to say</option><option>Urban</option><option>Rural</option>
                </select>
              </div>
            </div>
            <div className="toggle-row" style={{ cursor: "pointer" }} onClick={() => setFamilyHistory(!familyHistory)}>
              <div><b style={{ fontSize: 9 }}>Family history of thalassemia</b><div className="small">Sibling or parent diagnosed</div></div>
              <div className="toggle" style={familyHistory ? undefined : { background: "#c9d3d4" }}><i style={familyHistory ? undefined : { marginLeft: 0 }} /></div>
            </div>
            {familyHistory && <textarea className="input" style={{ marginTop: 8, minHeight: 50 }} placeholder="Details (optional)" value={form.family_history_text} onChange={set("family_history_text")} />}
            <label className="form-label" style={{ marginTop: 12 }}>REPORT / BLOOD SMEAR IMAGE * <span className="small">(required)</span></label>
            <label htmlFor="smear-input" className="upload" style={{ cursor: "pointer" }}>
              <div><b>{file ? `✓ ${file.name}` : "Click to attach your report or smear image"}</b>
                <div className="small">{file ? `${(file.size / 1024).toFixed(0)} KB — click to change` : "Required · PNG or JPEG · max 5 MB"}</div></div>
            </label>
            <input id="smear-input" type="file" accept="image/png,image/jpeg" onChange={pickFile} style={{ display: "none" }} />
            <div style={{ display: "flex", gap: 6, marginTop: 6, flexWrap: "wrap" }} role="radiogroup" aria-label="Type of image">
              <button type="button" role="radio" aria-checked={kind === "report"} className={"btn " + (kind === "report" ? "btn-primary" : "btn-outline")} style={{ padding: "5px 10px", fontSize: 9 }} onClick={() => setKind("report")}>📄 Lab report</button>
              <button type="button" role="radio" aria-checked={kind === "smear"} className={"btn " + (kind === "smear" ? "btn-primary" : "btn-outline")} style={{ padding: "5px 10px", fontSize: 9 }} onClick={() => setKind("smear")}>🔬 Blood-smear photo</button>
            </div>
            <div className="small" style={{ marginTop: 4 }}>Lab report: the values are read for you. Blood-smear photo: a cell-shape AI analyses it for your doctor. Your doctor sees the image; you only see the normal / abnormal flag.</div>
            {reading && <div className="small" style={{ marginTop: 6 }}>⏳ Reading values from your report…</div>}
            {!reading && fillNote && <div className="small" style={{ marginTop: 6, color: "var(--teal-800)" }}>{fillNote}</div>}
            {error && <div className="notice" role="alert">{error}</div>}
            <button className="btn btn-primary" disabled={busy || reading} style={{ width: "100%", marginTop: 12 }}>{busy ? "Submitting…" : "Submit for Doctor Review →"}</button>
            <div className="small" style={{ marginTop: 6 }}>Only the image is required. Without HbA2 and HbF the less accurate CBC-only check is used.</div>
          </form>

          <section className="card result">
            {!selected ? <div className="result-body"><p>No screening yet. Submit your lab values and a verified doctor will review them.</p></div> : <>
              <div className="result-top">
                <div className="eyebrow">{selected.final_class ? "DOCTOR-CONFIRMED RESULT" : "AUTOMATED SCREENING"} · CASE {caseNo(selected.id)}</div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <h2>{selected.final_class ? displayClass(selected.final_class) : (SCREEN[selected.screening_result] || SCREEN.incomplete).title}</h2>
                  <span className={"pill " + (selected.final_class ? pillClass(selected.final_class) : (SCREEN[selected.screening_result] || SCREEN.incomplete).pill)}>{selected.final_class ? displayClass(selected.final_class) : statusLabel(selected.status)}</span>
                </div>
                <div style={{ fontSize: 8, color: "#b8dadd", marginTop: 5 }}>
                  {selected.final_class
                    ? `Confirmed by ${selected.assigned_doctor_name || "your doctor"}.`
                    : "Quick screening only — detailed results are for your doctor. A doctor must confirm."}
                </div>
              </div>
              <div className="result-body">
                {selected.final_class
                  ? <div className="result-alert">{MESSAGE[selected.final_class]}</div>
                  : <div className="result-alert">{(SCREEN[selected.screening_result] || SCREEN.incomplete).text}</div>}
                {imgUrl && <img src={imgUrl} alt="Your blood smear" style={{ maxWidth: "100%", maxHeight: 150, borderRadius: 6, marginBottom: 8 }} />}
                <p>Research prototype — this is not a diagnosis. Your doctor may arrange confirmatory tests such as HPLC.</p>
                <label className="form-label" style={{ marginTop: 8 }}>FOLLOW-UP NOTE FOR YOUR DOCTOR</label>
                <div style={{ display: "flex", gap: 6 }}>
                  <input className="input" maxLength={2000} placeholder="e.g. transfusion done, feeling tired…" value={note} onChange={e => setNote(e.target.value)} />
                  <button type="button" className="btn btn-primary" disabled={!note.trim()} onClick={sendNote}>Send</button>
                </div>
                {updates.map(u => <div key={u.id} className="small" style={{ marginTop: 6 }}>• {u.text} <span style={{ opacity: .6 }}>· {fmtDate(u.created_at)}{u.seen_by_doctor ? " · seen ✓" : ""}</span></div>)}
              </div>
              <div className="result-footer" style={{ flexDirection: "column", gap: 8 }}>
                {selected.assigned_doctor_name
                  ? <span>Reviewing doctor: <b style={{ color: "var(--teal-900)" }}>{selected.assigned_doctor_name}</b> · {statusLabel(selected.status)}</span>
                  : <>
                    <span>Request a review from a verified doctor</span>
                    <div style={{ display: "flex", gap: 6 }}>
                      <select className="input" value={doctorId} onChange={e => setDoctorId(e.target.value)}>
                        <option value="">{doctors.length ? "Choose a doctor…" : "No verified doctors yet"}</option>
                        {doctors.map(d => <option key={d.user_id} value={d.user_id}>{d.full_name} · {d.specialty || "Hematology"}</option>)}
                      </select>
                      <button type="button" className="btn btn-primary" disabled={!doctorId} onClick={book}>Request</button>
                    </div>
                  </>}
                {message && <span style={{ color: "var(--teal-800)" }}>{message}</span>}
              </div>
            </>}
          </section>
        </div>
        <NearbyCare cases={cases} selectedCaseId={selected?.id} onBooked={loadAppts} />
        <section className="mt-16" id="my-appointments">
          <h3 style={{ fontSize: 16 }}>📅 My appointments</h3>
          <div className="card mt-16" style={{ padding: 6 }}>
            {appts.length === 0 && <div className="small" style={{ padding: 10 }}>No consultations booked yet. Use “Book consultation” above.</div>}
            {appts.map(a => <div key={a.id} style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap", padding: "10px 8px", borderTop: "1px solid #eef2f2" }}>
              <div style={{ flex: 1, minWidth: 220 }}>
                <b>{a.doctor_name}</b> <span className={"pill " + apptPill(a.status)}>{apptLabel(a.status)}</span>
                <div className="small">{fmtSlot(a.scheduled_time)} · {a.mode === "video" ? "📹 Video call" : "🏥 In person"} · Case {caseNo(a.case_id)}</div>
                {a.mode === "in_person" && a.clinic_name && <div className="small">{a.clinic_name}{a.clinic_address ? ` · ${a.clinic_address}` : ""}</div>}
                {a.doctor_note && <div className="small">Doctor's note: {a.doctor_note}</div>}
              </div>
              <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                {a.join_url && <a className="btn btn-primary" href={a.join_url} target="_blank" rel="noopener noreferrer">📹 Join video call</a>}
                {(a.status === "requested" || a.status === "confirmed") && <button type="button" className="btn btn-outline" onClick={() => cancelAppt(a.id)}>Cancel</button>}
              </div>
            </div>)}
          </div>
        </section>
        <section className="mt-16" id="my-results">
          <h3 style={{ fontSize: 16 }}>My Results</h3>
          <div className="card results-list mt-16">
            {cases.length === 0 && <div className="small" style={{ padding: 12 }}>No screenings yet.</div>}
            {cases.map(c => {
              const cls = c.final_class;
              return <div className="result-row" key={c.id} style={{ cursor: "pointer", background: selected?.id === c.id ? "var(--mint)" : undefined }} onClick={() => setSelected(c)}>
                <span className="drop">♦</span>
                <div><b>Case {caseNo(c.id)}</b> · {fmtDate(c.created_at)}<div className="small mono">Hb {fmt(c.cbc_hb)} · MCV {fmt(c.cbc_mcv)} · HbA2 {fmt(c.cbc_hba2)}%</div></div>
                <div style={{ display: "flex", gap: 6 }}>{cls && <span className={"pill " + pillClass(cls)}>{displayClass(cls)}</span>}<span className={"pill " + statusPill(c.status)}>{statusLabel(c.status)}</span></div>
              </div>;
            })}
          </div>
        </section>
      </main>
    </div>
    <BottomNav page="patient" navigate={navigate} user={user} logout={logout} />
  </div>;
}
