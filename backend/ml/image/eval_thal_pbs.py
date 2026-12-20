"""External check of the smear pipeline on ThalassemiaPBS (Mendeley doi:10.17632/gd9ysj73jd.1).
4 thalassemia patients (T1-T4), 20 smear photos each, no per-cell labels. Reports the per-patient shape profile,
which can only be compared descriptively with the Chula per-disease profiles (no cell-level accuracy is possible).
Usage (from backend/): venv\\Scripts\\python.exe ml\\image\\eval_thal_pbs.py <thal_pbs_dir>"""
import glob, json, os, sys

BACKEND = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, BACKEND)
from app import smear_service  # noqa: E402

root = sys.argv[1] if len(sys.argv) > 1 else r"C:\project\extra_data\thal_pbs"
out = {"dataset": "ThalassemiaPBS (Mendeley Data, doi:10.17632/gd9ysj73jd.1): 4 thalassemia patients x 20 smear photos, no cell labels",
       "patients": {}}
for d in sorted(p for p in glob.glob(os.path.join(root, "PBS T*")) if os.path.isdir(p)):
    totals, red, white, nrbc, images = {}, 0, 0, 0, 0
    for f in sorted(glob.glob(os.path.join(d, "*.png")) + glob.glob(os.path.join(d, "*.jpg"))):
        try:
            r = smear_service.analyze(open(f, "rb").read())
        except ValueError:
            continue
        images += 1; red += r["cells_analysed"]; white += r["white_cells"]; nrbc += r["nucleated_rbc"]
        for k, v in r["percentages"].items():
            totals[k] = totals.get(k, 0) + r["counts"][k]
    pct = {k: round(100 * v / max(red, 1), 1) for k, v in totals.items()}
    out["patients"][os.path.basename(d).replace("PBS ", "")] = {
        "images": images, "red_cells": red, "white_cells": white, "nucleated_rbc": nrbc,
        "nrbc_per_100_rbc": round(100 * nrbc / max(red, 1), 2),
        "shape_pct": pct,
        "thalassemia_associated_pct": round(sum(pct.get(k, 0) for k in smear_service.THAL_ASSOCIATED), 1),
        "abnormal_pct": round(100 - pct.get("normal", 0), 1)}
    print(os.path.basename(d), json.dumps(out["patients"][os.path.basename(d).replace("PBS ", "")]), flush=True)

path = smear_service.ARTIFACTS / "rbc_metrics.json"
m = json.loads(path.read_text()); m["external_thalassemia_pbs"] = out
path.write_text(json.dumps(m, indent=1))
print("written to", path)
