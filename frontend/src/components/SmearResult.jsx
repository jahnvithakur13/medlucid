import React from "react";

const ORDER = ["normal", "target_cell", "teardrop", "hypochromic", "elliptocyte", "schistocyte", "spherocyte", "stomatocyte", "spiculated"];

export default function SmearResult({ smear, compact = false }) {
  if (!smear) return null;
  const rows = ORDER.filter(k => smear.counts[k] > 0);
  const cross = Object.values(smear.model?.cross_dataset_accuracy_pct || {});
  return <div className="smear-result">
    <div className="smear-grid" style={{ gridTemplateColumns: compact ? "1fr" : "1.3fr 1fr" }}>
      <figure style={{ margin: 0 }}>
        <img src={`data:image/jpeg;base64,${smear.overlay_jpeg}`} alt="Blood smear with detected cells" style={{ width: "100%", borderRadius: 8, border: "1px solid #dfe7e8" }} />
        <figcaption className="small" style={{ marginTop: 4 }}>
          <span style={{ color: "#148c96" }}>■</span> normal · <span style={{ color: "#dc2846" }}>■</span> abnormal shape (heatmap = Grad-CAM) · <span style={{ color: "#5a3cc8" }}>■</span> white cell · <span style={{ color: "#e68c00" }}>■</span> nucleated red cell.
          {smear.mode === "single_cell" ? " Single-cell image." : ` ${smear.cells_analysed} separate red cells analysed; overlapping cells are skipped.`}
        </figcaption>
      </figure>
      <div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 8 }}>
          <span className="pill pill-trait">Thalassemia-associated shapes: {smear.thalassemia_associated_pct}%</span>
          <span className="pill pill-referred">Any abnormal shape: {smear.abnormal_pct}%</span>
          {smear.white_cells != null && <span className="pill">White cells: {smear.white_cells}</span>}
          {smear.nucleated_rbc != null && <span className="pill" title="Nucleated red cells per 100 red cells. Raised NRBCs are typical of thalassemia major but also occur in other conditions.">NRBC: {smear.nucleated_rbc} ({smear.nrbc_per_100_rbc}/100 RBC)</span>}
        </div>
        {rows.map(k => <div className="prob" key={k}>
          <div className="prob-head"><span>{smear.labels[k]}</span><b>{smear.counts[k]} · {smear.percentages[k]}%</b></div>
          <div className="prob-track"><div className="prob-fill" style={{ width: `${smear.percentages[k]}%`, background: k === "normal" ? "var(--teal-800)" : undefined }} /></div>
        </div>)}
        {smear.low_confidence_cells > 0 && <div className="small" style={{ marginTop: 6 }}>{smear.low_confidence_cells} cell(s) had a low model score (&lt;50%).</div>}
      </div>
    </div>
    {smear.gallery?.length > 0 && <>
      <label className="form-label" style={{ marginTop: 12 }}>MOST CONFIDENT ABNORMAL CELLS · GRAD-CAM</label>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {smear.gallery.map((g, i) => <div key={i} style={{ textAlign: "center", fontSize: 8, width: 96 }}>
          <img src={`data:image/png;base64,${g.image_png}`} alt={g.label} width={96} height={96} style={{ borderRadius: 6 }} />
          <div>{g.label}</div><div className="small">{Math.round(g.score * 100)}%</div>
        </div>)}
      </div>
    </>}
    <div className="reading" style={{ marginTop: 10 }}>
      <b>About this model:</b> CNN trained on {smear.model?.test_accuracy_pct != null && <>red-cell shapes from two public datasets (Thailand + Indonesia) and white cells / normoblasts from MLL23 (Germany); held-out red-cell test accuracy {smear.model.test_accuracy_pct}% (balanced {smear.model.test_balanced_accuracy_pct}%)</>}
      {cross.length > 0 && <>, but only {Math.min(...cross)}–{Math.max(...cross)}% when tested on the lab it was not trained on</>}. {smear.warning}
    </div>
  </div>;
}
