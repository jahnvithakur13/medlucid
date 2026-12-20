import React, { useState } from "react";
import { CLASSES, displayClass, pct } from "../api";
import CountUp from "./CountUp";

// Ordinal ramp (one hue, light -> dark) = severity order Normal -> Major. Validated with the dataviz validator.
export const CLASS_COLOR = { Normal: "#86b6ef", Minor: "#3987e5", Intermedia: "#1c5cab", Major: "#0d366b" };
const SUPPORTS = "#e34948", AGAINST = "#2a78d6";                 // diverging pair, neutral axis between
const GOOD = "#0ca30c", SERIOUS = "#ec835a", CRITICAL = "#d03b3b"; // status colours - always paired with an icon + label

/* ---- hover/focus tooltip shared by every chart; text is rendered by React, never as HTML ---- */
function useTip() {
  const [tip, setTip] = useState(null);
  const at = (e, lines) => {
    const box = e.currentTarget.closest(".viz").getBoundingClientRect();
    setTip({ x: e.clientX - box.left, y: e.clientY - box.top, lines });
  };
  const bind = (lines) => ({
    tabIndex: 0,
    onPointerMove: (e) => at(e, lines),
    onPointerLeave: () => setTip(null),
    onFocus: (e) => {
      const box = e.currentTarget.closest(".viz").getBoundingClientRect(), r = e.currentTarget.getBoundingClientRect();
      setTip({ x: r.left - box.left + r.width / 2, y: r.top - box.top, lines });
    },
    onBlur: () => setTip(null),
  });
  const el = tip && <div className="viz-tip" role="tooltip" style={{ left: Math.max(0, tip.x + 12), top: tip.y + 14 }}>
    {tip.lines.map((l, i) => <div key={i} className={i === 0 ? "viz-tip-main" : "viz-tip-sub"}>{l}</div>)}
  </div>;
  return [bind, el];
}

function TableView({ caption, head, rows }) {
  return <details className="viz-table">
    <summary>View as table</summary>
    <table><caption>{caption}</caption><thead><tr>{head.map(h => <th key={h}>{h}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody></table>
  </details>;
}

/* 1 - model score for each class */
export function ProbabilityBars({ probs, predicted }) {
  const [bind, tip] = useTip();
  return <div className="viz">
    {CLASSES.map(c => {
      const v = probs?.[c] ?? 0;
      return <div key={c} className="vrow" {...bind([`${displayClass(c)}: ${pct(v)}`, c === predicted ? "Predicted class" : "Uncalibrated model score"])}>
        <span className="vlabel" style={c === predicted ? { fontWeight: 700 } : undefined}>{c === predicted ? "★ " : ""}{displayClass(c)}</span>
        <div className="vtrack">
          <i style={{ width: `${v * 82}%`, background: CLASS_COLOR[c], minWidth: v > 0 ? 3 : 0 }} />
          <b className="vval">{pct(v)}</b>
        </div>
      </div>;
    })}
    <div className="vnote" style={{ background: "none", padding: 0, marginTop: 4 }}>★ predicted class</div>
    {tip}
    <TableView caption="Model scores" head={["Class", "Score"]} rows={CLASSES.map(c => [displayClass(c), pct(probs?.[c] ?? 0)])} />
  </div>;
}

/* 2 - how decisive the model is: gap between its top two classes */
export function CertaintyMeter({ probs }) {
  const sorted = CLASSES.map(c => [c, probs?.[c] ?? 0]).sort((a, b) => b[1] - a[1]);
  const [top, second] = sorted;
  const gap = top[1] - second[1];
  const level = gap >= 0.4 ? { name: "High", icon: "✓", color: GOOD } : gap >= 0.2 ? { name: "Moderate", icon: "▲", color: SERIOUS } : { name: "Low", icon: "⚑", color: CRITICAL };
  return <div className="viz">
    <div className="vmeter" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(gap * 100)} aria-label="Model decisiveness">
      <i style={{ width: `${Math.max(gap * 100, 2)}%`, background: level.color }} />
    </div>
    <div className="vmeter-text"><b><span style={{ color: level.color }}>{level.icon}</span> {level.name} decisiveness</b>
      <span>{displayClass(top[0])} {pct(top[1])} vs {displayClass(second[0])} {pct(second[1])} · gap {Math.round(gap * 100)} pts</span></div>
    {gap < 0.2 && <div className="vnote">The model is torn between two classes — weigh the labs yourself.</div>}
  </div>;
}

/* 3 - which inputs pushed the score up or down (diverging around zero) */
export function ContributionChart({ factors, cls }) {
  const [bind, tip] = useTip();
  const max = Math.max(...(factors || []).map(f => Math.abs(f.contribution)), 0.0001);
  return <div className="viz">
    <div className="vlegend"><span><i style={{ background: AGAINST }} /> argues against</span><span><i style={{ background: SUPPORTS }} /> supports “{displayClass(cls)}”</span></div>
    {(factors || []).map(f => {
      const w = (Math.abs(f.contribution) / max) * 36, pos = f.contribution >= 0;
      return <div key={f.feature} className="vrow vrow-div" {...bind([`${f.label}: ${pos ? "+" : "−"}${Math.abs(f.contribution).toFixed(2)}`,
        `Replacing it with the training median (${f.reference_median}) changes the score by ${pos ? "−" : "+"}${Math.abs(f.contribution).toFixed(2)}`])}>
        <span className="vlabel">{f.label}</span>
        <div className="vdiv">
          <span className="vaxis" />
          <i style={{ [pos ? "left" : "right"]: "50%", width: `${Math.max(w, 0.6)}%`, background: pos ? SUPPORTS : AGAINST, borderRadius: pos ? "0 4px 4px 0" : "4px 0 0 4px" }} />
          <b className="vval" style={{ [pos ? "left" : "right"]: `${50 + w + 1}%` }}>{pos ? "+" : "−"}{Math.abs(f.contribution).toFixed(2)}</b>
        </div>
      </div>;
    })}
    {tip}
    <TableView caption="Factor contributions" head={["Input", "Median", "Contribution"]} rows={(factors || []).map(f => [f.label, f.reference_median, f.contribution.toFixed(2)])} />
  </div>;
}

/* 4 - each lab value placed on its typical range */
const REF = {
  hemoglobin: { label: "Hemoglobin", unit: "g/dL", lo: 12, hi: 17, min: 0, max: 20 },
  mcv: { label: "MCV", unit: "fL", lo: 80, hi: 100, min: 40, max: 120 },
  mch: { label: "MCH", unit: "pg", lo: 27, hi: 33, min: 10, max: 40 },
  hba2: { label: "HbA2", unit: "%", lo: 2, hi: 3.5, min: 0, max: 8 },
  hbf: { label: "HbF", unit: "%", lo: 0, hi: 1, min: 0, max: 10 },
  rdw: { label: "RDW-CV", unit: "%", lo: 11.5, hi: 14.5, min: 5, max: 30 },
};
export function RangeGauges({ values }) {
  const [bind, tip] = useTip();
  const rows = Object.entries(REF).map(([k, r]) => ({ k, r, v: values?.[k] })).filter(x => x.v !== null && x.v !== undefined);
  const pos = (r, v) => Math.min(100, Math.max(0, ((v - r.min) / (r.max - r.min)) * 100));
  const status = (r, v) => v < r.lo ? { t: "Low", i: "▼", c: SERIOUS } : v > r.hi ? { t: "High", i: "▲", c: CRITICAL } : { t: "In range", i: "✓", c: GOOD };
  return <div className="viz">
    {rows.map(({ k, r, v }) => {
      const s = status(r, v), off = v > r.max || v < r.min;
      return <div key={k} className="vgauge" {...bind([`${r.label}: ${v} ${r.unit} — ${s.t}`, `Typical range ${r.lo}–${r.hi} ${r.unit}`])}>
        <div className="vgauge-head"><b>{r.label}</b><span className="mono">{v} {r.unit}</span>
          <span className="vstatus"><span style={{ color: s.c }}>{s.i}</span> {s.t}{off ? " · off scale" : ""}</span></div>
        <div className="vgauge-track">
          <span className="vband" style={{ left: `${pos(r, r.lo)}%`, width: `${pos(r, r.hi) - pos(r, r.lo)}%` }} />
          <span className="vdot" style={{ left: `${pos(r, v)}%` }} />
        </div>
        <div className="vgauge-scale"><span>{r.min}</span><span>typical {r.lo}–{r.hi}</span><span>{r.max}</span></div>
      </div>;
    })}
    {tip}
    <div className="vnote">Typical adult reference ranges — a general guide only; they vary by lab, age and sex. HbA2 ≥ 3.5% is the usual marker of β-thalassemia trait.</div>
    <TableView caption="Lab values vs typical range" head={["Test", "Value", "Typical range", "Status"]}
      rows={rows.map(({ r, v }) => [r.label, `${v} ${r.unit}`, `${r.lo}–${r.hi}`, status(r, v).t])} />
  </div>;
}

/* 5 - how trustworthy is the model overall (internal vs baseline vs external, per-class recall, by region) */
function HBars({ items, bind }) {
  return items.map(it => <div key={it.name} className="vrow" {...bind(it.tip || [`${it.name}: ${it.value}%`])}>
    <span className="vlabel">{it.name}</span>
    <div className="vtrack"><i style={{ width: `${(it.value ?? 0) * 0.82}%`, background: it.color || AGAINST, minWidth: it.value > 0 ? 3 : 0 }} /><b className="vval">{it.value}%</b></div>
  </div>);
}
export function PerformanceCharts({ info, variant, region }) {
  const [bind, tip] = useTip();
  const m = info?.models?.[variant];
  if (!m) return <div className="viz"><div className="vnote">Loading model audit…</div></div>;
  const ext = m.external_bangladesh, groups = m.fairness_by_residence;
  const GREY = "#9aa5ab";
  const accuracy = [
    { name: "Internal test", value: m.internal_test.accuracy_pct, tip: [`Internal test accuracy: ${m.internal_test.accuracy_pct}%`, `95% CI ${m.internal_test.accuracy_95ci_pct.join("–")}% · agreement with rule-based labels`] },
    { name: "Always “Normal”", value: m.majority_baseline_accuracy_pct, color: GREY, tip: [`Majority-class baseline: ${m.majority_baseline_accuracy_pct}%`, "What guessing the commonest class would score"] },
    ...(ext?.n ? [{ name: `External (n=${ext.n})`, value: ext.accuracy_pct, tip: [`External accuracy: ${ext.accuracy_pct}%`, `Sensitivity ${ext.thalassemia_sensitivity_pct}% · Bangladesh cohort`] }] : []),
  ];
  const recall = CLASSES.map(c => ({ name: displayClass(c), value: m.internal_test.per_class_recall_pct?.[c] ?? 0, color: CLASS_COLOR[c] }));
  return <div className="viz">
    <div className="vtitle">Accuracy · {variant === "full" ? "Full model (CBC + HbA2 + HbF)" : "CBC-only model"}</div>
    <HBars items={accuracy} bind={bind} />
    <div className="vtitle">Recall by class (internal test)</div>
    <HBars items={recall} bind={bind} />
    {groups && <><div className="vtitle">Accuracy by residence (external)</div>
      <HBars items={Object.entries(groups).map(([g, v]) => ({ name: `${g}${g === region ? " ← this patient" : ""} (n=${v.n})`, value: v.accuracy_pct }))} bind={bind} /></>}
    {tip}
    <div className="vnote">{ext?.not_evaluated ? `No external validation: ${ext.not_evaluated} ` : ""}Internal accuracy is measured against rule-generated labels, so it is optimistic. Review every case independently.</div>
    <TableView caption="Model audit" head={["Measure", "Value"]} rows={[...accuracy, ...recall].map(x => [x.name, `${x.value}%`])} />
  </div>;
}

/* 6 - class mix of the queue (thin segmented bar + legend) */
export function ClassMixBar({ counts, total }) {
  const [bind, tip] = useTip();
  if (!total) return null;
  return <div className="viz">
    <div className="vseg" role="img" aria-label="Predicted class mix of waiting cases">
      {CLASSES.filter(c => counts[c]).map(c => <i key={c} style={{ flex: counts[c], background: CLASS_COLOR[c] }} {...bind([`${displayClass(c)}: ${counts[c]} case${counts[c] > 1 ? "s" : ""}`, `${Math.round((100 * counts[c]) / total)}% of the queue`])} />)}
    </div>
    <div className="vlegend">{CLASSES.map(c => <span key={c}><i style={{ background: CLASS_COLOR[c] }} /> {displayClass(c)} <b>{counts[c] || 0}</b></span>)}</div>
    {tip}
  </div>;
}

/* ---- admin dashboard pieces ---- */
const fmtDay = (d) => new Date(d + "T00:00:00").toLocaleDateString("en-IN", { day: "2-digit", month: "short" });

export function StatTile({ label, value, sub, onClick, hint }) {
  const body = <><div className="stat-tile-label">{label}</div><div className="stat-tile-value"><CountUp value={value ?? "—"} /></div>{sub && <div className="stat-tile-sub">{sub}</div>}</>;
  return onClick
    ? <button type="button" className="stat-tile click" onClick={onClick} title={hint} aria-label={`${label}: ${value}. ${hint || "Open details"}`}>{body}<span className="stat-tile-go" aria-hidden="true">→</span></button>
    : <div className="stat-tile">{body}</div>;
}

export function ColumnChart({ data, title, color = "#2a78d6" }) {
  const [bind, tip] = useTip();
  const max = Math.max(1, ...data.map(d => d.count));
  const total = data.reduce((s, d) => s + d.count, 0);
  return <div className="viz">
    <div className="vcol-head"><b>{title}</b><span>{total} in {data.length} days</span></div>
    <div className="vcols" role="img" aria-label={`${title}, last ${data.length} days, ${total} total`}>
      {data.map(d => <div key={d.date} className="vcol" {...bind([`${d.count} · ${fmtDay(d.date)}`])}>
        <i style={{ height: `${(d.count / max) * 100}%`, background: color, minHeight: d.count ? 3 : 0 }} />
      </div>)}
    </div>
    <div className="vcol-axis"><span>{fmtDay(data[0].date)}</span><span>peak {max}/day</span><span>{fmtDay(data[data.length - 1].date)}</span></div>
    {tip}
    <TableView caption={title} head={["Date", "Count"]} rows={data.map(d => [fmtDay(d.date), d.count])} />
  </div>;
}

export function CountBars({ items, color = "#2a78d6", empty = "No data yet." }) {
  const [bind, tip] = useTip();
  const max = Math.max(1, ...items.map(i => i.value));
  if (!items.length || items.every(i => !i.value)) return <div className="vnote">{empty}</div>;
  return <div className="viz">
    {items.map(i => <div key={i.name} className="vrow" {...bind([`${i.name}: ${i.value}`, i.sub].filter(Boolean))}>
      <span className="vlabel">{i.name}</span>
      <div className="vtrack"><i style={{ width: `${(i.value / max) * 78}%`, background: i.color || color, minWidth: i.value ? 3 : 0 }} /><b className="vval">{i.value}</b></div>
    </div>)}
    {tip}
    <TableView caption="Values" head={["Name", "Count"]} rows={items.map(i => [i.name, i.value])} />
  </div>;
}
