import React, { useEffect, useState } from "react";
import SmearResult from "../components/SmearResult";
import ScreeningResult from "../components/ScreeningResult";
import Sidebar from "../components/Sidebar";
import BottomNav from "../components/BottomNav";
import BackButton from "../components/BackButton";
import { CertaintyMeter, ContributionChart, PerformanceCharts, ProbabilityBars, RangeGauges } from "../components/viz";
import { api, apiImage, caseNo, displayClass, fmt, fmtDate, initials, pct, pillClass, statusLabel, statusPill, CLASSES } from "../api";

export default function CaseDetail({ user, navigate, logout, caseId, back, canBack }) {
  const [c, setC] = useState(null);
  const [info, setInfo] = useState(null);
  const [smear, setSmear] = useState(null);
  const [trust, setTrust] = useState(null);
  const [colleagues, setColleagues] = useState([]);
  const [mode, setMode] = useState(null);
  const [finalClass, setFinalClass] = useState("");
  const [referTo, setReferTo] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [imgUrl, setImgUrl] = useState(null);
  const [updates, setUpdates] = useState([]);

  const load = () => api(`/doctor/cases/${caseId}`).then(setC).catch(e => setError(e.message));
  useEffect(() => {
    if (!caseId) return;
    load();
    setSmear(null);
    api(`/doctor/cases/${caseId}/smear-analysis`).then(setSmear).catch(() => {});
    api("/ml/model-info").then(setInfo).catch(() => {});
    api("/doctor/trust-score").then(setTrust).catch(() => {});
    api("/doctor/doctors").then(setColleagues).catch(() => {});
  }, [caseId]);

  useEffect(() => {
    if (!caseId || !c) return;
    let url = null, alive = true;
    setImgUrl(null);
    if (c.has_smear) apiImage(`/doctor/cases/${caseId}/smear`).then(u => { url = u; alive ? setImgUrl(u) : URL.revokeObjectURL(u); }).catch(() => {});
    api(`/doctor/cases/${caseId}/updates`).then(u => alive && setUpdates(u)).catch(() => {});
    return () => { alive = false; if (url) URL.revokeObjectURL(url); };
  }, [caseId, c?.id, c?.has_smear]);

  const decide = async (decision) => {
    setError(""); setMessage("");
    const body = { decision, notes: notes || null };
    if (decision === "modify") body.final_class = finalClass;
    if (decision === "refer") body.referred_to_doctor_id = Number(referTo);
    try {
      const r = await api(`/doctor/cases/${caseId}/decision`, { method: "POST", body });
      setMessage(r.message); setMode(null);
      await load();
      api("/doctor/trust-score").then(setTrust).catch(() => {});
    } catch (e) { setError(e.message); }
  };

  if (!caseId) return <div className="doctor-layout"><Sidebar active="case" navigate={navigate} user={user} />
    <main className="doctor-content"><h1>Case Detail</h1><p className="subtitle">Pick a case from the queue first.</p><button className="btn btn-primary" onClick={() => navigate("queue")}>Go to Case Queue →</button></main>
    <BottomNav page="case" navigate={navigate} user={user} logout={logout} /></div>;

  const p = c?.prediction;
  const cls = p?.predicted_class;
  const done = c?.status === "confirmed";
  const maxAbs = Math.max(...(p?.top_factors || []).map(f => Math.abs(f.contribution)), 0.0001);
  const classTrust = trust?.by_predicted_class?.[cls];

  return <div className="doctor-layout">
    <Sidebar active="case" navigate={navigate} user={user} />
    <main className="doctor-content">
      <BackButton back={back} canBack={canBack} />
      <div className="subtitle" style={{ marginBottom: 10 }}><span style={{ cursor: "pointer" }} onClick={() => navigate("queue")}>Case Queue</span>　›　Case {caseNo(caseId)}{c ? ` – ${c.patient_name}` : ""}</div>
      {error && <div className="notice" role="alert">{error}</div>}
      {message && <div className="notice" style={{ background: "var(--mint)", color: "var(--teal-800)" }}>{message}</div>}
      {c && <>
        <section className="card case-top">
          <div className="case-person"><div className="case-avatar">{initials(c.patient_name)}</div><div>
            <b style={{ fontFamily: "Playfair Display", fontSize: 17 }}>{c.patient_name}</b> <span className="small">· Age {fmt(c.age)} · {c.region || "Region n/a"} · {fmtDate(c.created_at)}</span>
            <div className="small">Weight {c.weight_kg ?? "—"} kg · Blood type {c.blood_type || "—"} · BP {c.bp_systolic && c.bp_diastolic ? `${c.bp_systolic}/${c.bp_diastolic}` : "—"} mmHg</div>
            <div style={{ display: "flex", gap: 5, flexWrap: "wrap", marginTop: 4 }}>
              {p ? <span className={"pill " + pillClass(cls)}>Predicted: {displayClass(cls)} · {pct(p?.confidence)}</span>
                : <span className="pill pill-major">No AI prediction — lab values incomplete</span>}
              <span className={"pill " + statusPill(c.status)}>{statusLabel(c.status)}{done ? `: ${displayClass(c.final_class)}` : ""}</span>
              {p?.model_variant === "cbc_only" && <span className="pill pill-major">⚑ CBC-only model — low reliability</span>}
            </div>
          </div></div>
          {!done && <div className="actions">
            <button className="btn btn-outline" onClick={() => setMode(mode === "modify" ? null : "modify")}>Modify</button>
            <button className="btn" onClick={() => setMode(mode === "refer" ? null : "refer")}>Refer ↗</button>
            <button className="btn btn-primary" disabled={!p} onClick={() => decide("accept")}>✓ Accept & Confirm</button>
          </div>}
        </section>
        {mode && !done && <section className="card mt-16" style={{ padding: 14, display: "flex", gap: 8, alignItems: "flex-end", flexWrap: "wrap" }}>
          {mode === "modify" && <div><label className="form-label">Final class</label>
            <select className="input" value={finalClass} onChange={e => setFinalClass(e.target.value)}>
              <option value="">Choose…</option>{CLASSES.map(x => <option key={x} value={x}>{displayClass(x)}</option>)}
            </select></div>}
          {mode === "refer" && <div><label className="form-label">Refer to</label>
            <select className="input" value={referTo} onChange={e => setReferTo(e.target.value)}>
              <option value="">{colleagues.length ? "Choose a doctor…" : "No other verified doctors"}</option>
              {colleagues.map(d => <option key={d.user_id} value={d.user_id}>{d.full_name}</option>)}
            </select></div>}
          <div style={{ flex: 1, minWidth: 180 }}><label className="form-label">Notes (optional)</label><input className="input" value={notes} onChange={e => setNotes(e.target.value)} /></div>
          <button className="btn btn-primary" disabled={mode === "modify" ? !finalClass : !referTo} onClick={() => decide(mode)}>{mode === "modify" ? "Confirm modified class" : "Send referral"}</button>
        </section>}
        <div className="case-body">
          <section className="card explain-card">
            <span className="pill" style={{ background: "#103f47", color: "#f3c34e" }}>★ MODEL PREDICTION</span>
            {!p && <div className="reading">The patient did not enter Hb, MCV, MCH and age, so no model score exists. Review the attached image and use Modify to set the class.</div>}
            {p && <div className="viz-grid mt-16">
              <div>
                <label className="form-label">MODEL SCORE BY CLASS (UNCALIBRATED)</label>
                <ProbabilityBars probs={p?.class_probabilities} predicted={cls} />
                <label className="form-label" style={{ marginTop: 16 }}>HOW DECISIVE IS THE MODEL?</label>
                <CertaintyMeter probs={p?.class_probabilities} />
              </div>
              <div>
                <label className="form-label">WHAT DROVE THE SCORE</label>
                <ContributionChart factors={p?.top_factors} cls={cls} />
              </div>
            </div>}
            <label className="form-label" style={{ marginTop: 20 }}>LAB VALUES VS TYPICAL RANGE</label>
            <RangeGauges values={{ hemoglobin: c.cbc_hb, mcv: c.cbc_mcv, mch: c.cbc_mch, hba2: c.cbc_hba2, hbf: c.cbc_hbf, rdw: c.cbc_rdw }} />
            <label className="form-label" style={{ marginTop: 20 }}>BLOOD SMEAR IMAGE</label>
            {imgUrl
              ? <a href={imgUrl} target="_blank" rel="noreferrer"><img src={imgUrl} alt="Patient blood smear" style={{ width: "100%", maxWidth: 420, borderRadius: 6, border: "1px solid #dfe6e7" }} /></a>
              : <div className="small">{c.has_smear ? "Loading image…" : "No image attached by the patient."}</div>}
            <div className="small" style={{ marginTop: 4 }}>The patient's own image. If it is a blood-smear photo, the red-cell CNN result with Grad-CAM heatmaps appears in its own section below; a lab-report photo is not analysed.</div>
            <div className="reading"><b>Reading this:</b> each bar on “What drove the score” shows how much the score for “{displayClass(cls)}” drops when that input is replaced by the training-set median (perturbation importance, not SHAP). Red supports the prediction; blue argues against it.</div>
            {p?.warning && <div className="reading" style={{ background: "var(--blush)", color: "#9c4a5e" }}>{p.warning}</div>}
          </section>
          <div>
            <section className="viz-card" style={{ marginTop: 0 }}><h3>★ Model & fairness audit</h3><PerformanceCharts info={info} variant={p?.model_variant} region={c.region} /></section>
            <section className="stat-card"><div className="form-label">★ YOUR TRUST SCORE — {displayClass(cls).toUpperCase()}</div>
              {classTrust
                ? <><div><span className="big-number">{pct(classTrust.agreement_rate)}</span> <span className="small">agreement with AI, {classTrust.reviewed} case(s)</span></div>
                  <div className="factor-bar mt-16"><i style={{ width: pct(classTrust.agreement_rate), background: "var(--teal-800)" }} /></div></>
                : <div className="small">No reviews in this category yet.</div>}
              <div className="small" style={{ marginTop: 8 }}>Overall: {trust?.agreement_rate != null ? `${pct(trust.agreement_rate)} of ${trust.total_reviewed}` : "—"}</div>
            </section>
            <section className="stat-card"><div className="form-label">PATIENT FOLLOW-UP NOTES</div>
              {updates.length === 0 ? <div className="small">No follow-ups from the patient.</div>
                : updates.map(u => <div key={u.id} style={{ fontSize: 9, lineHeight: 1.5, marginBottom: 6 }}>• {u.text} <span style={{ opacity: .6 }}>· {fmtDate(u.created_at)}</span></div>)}
            </section>
            <section className="stat-card"><div className="form-label">FAMILY HISTORY</div>
              <div style={{ fontSize: 9, lineHeight: 1.5, color: "#66757b" }}>{c.family_history_text || "None reported."}</div>
            </section>
          </div>
        </div>
        <section className="card mt-16" style={{ padding: 16 }}>
          <span className="pill" style={{ background: "#103f47", color: "#f3c34e" }}>★ HbE / α-THALASSEMIA PATTERN SCREEN (CBC + RDW)</span>
          <div className="mt-16"><ScreeningResult screening={c.screening} /></div>
        </section>
        {smear && <section className="card mt-16" id="smear" style={{ padding: 16 }}>
          <span className="pill" style={{ background: "#103f47", color: "#f3c34e" }}>★ BLOOD SMEAR · RED-CELL MORPHOLOGY (CNN + GRAD-CAM)</span>
          <div className="mt-16"><SmearResult smear={smear} /></div>
        </section>}
      </>}
    </main>
    <BottomNav page="case" navigate={navigate} user={user} logout={logout} />
  </div>;
}
