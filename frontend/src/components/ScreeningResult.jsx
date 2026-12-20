import React from "react";

const ORDER = ["normal", "alpha_possible", "hbe_trait", "other_thal"];

export default function ScreeningResult({ screening }) {
  if (!screening) return <div className="small">Not run: add RDW (%) from the CBC report to get the HbE / α-thalassemia pattern screen.</div>;
  const s = screening;
  return <div>
    <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 8 }}>
      <span className={"pill " + (s.predicted_pattern === "normal" ? "pill-normal" : "pill-trait")}>Pattern: {s.display_label}</span>
      <span className="pill pill-referred">Any abnormal pattern: {Math.round(s.abnormal_probability * 100)}%</span>
      <span className="pill" title="Published screening rule (MCV < 80 fL or MCH < 27 pg)">MCV/MCH rule: {s.rule_mcv80_or_mch27_positive ? "positive" : "negative"}</span>
    </div>
    {ORDER.filter(k => k in s.probabilities).map(k => <div className="prob" key={k}>
      <div className="prob-head"><span>{s.class_labels?.[k] || k}</span><b>{Math.round(s.probabilities[k] * 100)}%</b></div>
      <div className="prob-track"><div className="prob-fill" style={{ width: `${s.probabilities[k] * 100}%`, background: k === "normal" ? "var(--teal-800)" : undefined }} /></div>
    </div>)}
    <div className="reading" style={{ marginTop: 10 }}>
      <b>About this model:</b> trained on 5,778 Thai CBCs (Hb, MCV, MCH, RDW) with Hb-typing labels;
      {s.external_accuracy_pct != null && <> {s.external_accuracy_pct}% accuracy on a separate 625-person Thai hospital set</>}.
      Telling abnormal from normal is about as good as the simple MCV/MCH rule; the added value is suggesting HbE vs α patterns, which is only moderately reliable. {s.warning}
    </div>
  </div>;
}
