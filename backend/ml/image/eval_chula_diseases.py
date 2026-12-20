"""Descriptive check on Chula RBC-12's unlabelled per-disease smears ("RBC Diseases" folder: hereditary elliptocytosis,
hereditary spherocytosis, iron-deficiency anemia, megaloblastic anemia, thalassemia).
There are no per-cell labels, so this only shows which cell shapes the CNN finds in each disease; it is NOT an accuracy measure.
Usage (from backend/): python ml/image/eval_chula_diseases.py <Chula-RBC-12-Dataset dir>"""
import glob, json, os, sys

BACKEND = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, BACKEND)
from app import smear_service  # noqa: E402

root = os.path.join(sys.argv[1], "RBC Diseases")
out = {"dataset": "Chula RBC-12 'RBC Diseases' folder (unlabelled per-disease smear photographs)", "diseases": {}}
for d in sorted(p for p in glob.glob(os.path.join(root, "*")) if os.path.isdir(p)):
    totals, red, images = {}, 0, 0
    for f in sorted(glob.glob(os.path.join(d, "*.JPG")) + glob.glob(os.path.join(d, "*.jpg")) + glob.glob(os.path.join(d, "*.png"))):
        try:
            r = smear_service.analyze(open(f, "rb").read())
        except ValueError:
            continue
        images += 1; red += r["cells_analysed"]
        for k in r["percentages"]:
            totals[k] = totals.get(k, 0) + r["counts"][k]
    pct = {k: round(100 * v / max(red, 1), 1) for k, v in totals.items()}
    name = os.path.basename(d)
    out["diseases"][name] = {"images": images, "red_cells": red, "shape_pct": pct,
                             "thalassemia_associated_pct": round(sum(pct.get(k, 0) for k in smear_service.THAL_ASSOCIATED), 1),
                             "abnormal_pct": round(100 - pct.get("normal", 0), 1)}
    print(name, json.dumps({k: v for k, v in out["diseases"][name].items() if k != "shape_pct"}), flush=True)
path = smear_service.ARTIFACTS / "chula_disease_check.json"
path.write_text(json.dumps(out, indent=1)); print("written to", path)
