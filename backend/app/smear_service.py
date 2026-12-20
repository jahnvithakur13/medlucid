"""Blood-smear red-cell morphology analysis: segmentation -> CNN (ONNX) -> class-activation heatmaps."""

import base64
import io
import json
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, UnidentifiedImageError
from scipy import ndimage as ndi

ML_DIR = Path(__file__).resolve().parent.parent / "ml"
ARTIFACTS = ML_DIR / "artifacts" / "image"
if str(ML_DIR / "image") not in sys.path:
    sys.path.insert(0, str(ML_DIR / "image"))

import cells  # noqa: E402

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
THAL_ASSOCIATED = ("target_cell", "teardrop", "hypochromic", "elliptocyte")
GALLERY_SIZE = 8
WARNING = (
    "Research prototype. The cell classifier recognises red-cell shapes only; it does not diagnose thalassemia "
    "or its type. Shapes such as target cells, teardrop cells and hypochromic cells also occur in iron deficiency, "
    "liver disease and other conditions. White cells and nucleated red cells are only flagged and counted, not typed. "
    "Accuracy drops sharply on smears from labs it was not trained on. "
    "A haematologist must review the smear."
)
COLOURS = {"normal": (20, 140, 150), "white_cell": (90, 60, 200), "nucleated_rbc": (230, 140, 0)}
NON_RED = ("white_cell", "nucleated_rbc")
ABNORMAL_COLOUR = (220, 40, 70)


@lru_cache
def load_model():
    import onnxruntime as ort

    session = ort.InferenceSession(str(ARTIFACTS / "rbc_cnn.onnx"), providers=["CPUExecutionProvider"])
    weights = np.load(ARTIFACTS / "rbc_cam_weights.npz")["W"]
    metrics = json.loads((ARTIFACTS / "rbc_metrics.json").read_text())
    return session, weights, metrics


def model_info():
    _, _, m = load_model()
    out = {k: m[k] for k in ("classes", "labels", "datasets", "split", "train_cells", "majority_baseline_accuracy_pct") if k in m}
    out["test"] = {k: {f: v[f] for f in ("n_cells", "n_smears", "accuracy_pct", "accuracy_95ci_pct", "balanced_accuracy_pct",
                                          "macro_f1_pct", "per_class_recall_pct")} for k, v in m.get("test", {}).items()}
    out["cross_dataset"] = {k: {f: v[f] for f in ("n_cells", "accuracy_pct", "balanced_accuracy_pct", "macro_f1_pct")}
                            for k, v in m.get("cross_dataset", {}).items()}
    for k in ("red_cells_called_white_or_nucleated_pct", "external_thalassemia_pbs"):
        if k in m:
            out[k] = m[k]
    out["warning"] = WARNING
    return out


def _classify(crops, infos=None):
    session, W, _ = load_model()
    x = np.stack(crops).astype(np.float32)[:, None] / 255.0
    probs, feats = [], []
    for i in range(0, len(x), 256):
        p, f = session.run(["probs", "features"], {"image": x[i:i + 256]})
        probs.append(p); feats.append(f)
    probs, feats = np.concatenate(probs), np.concatenate(feats)
    pred = probs.argmax(1)
    if infos is not None:
        # A white-cell / NRBC call needs nucleus-stained pixels. Without them, use the best red-cell class: on smears
        # from other labs the CNN otherwise mistakes dense red cells for normoblasts.
        red = [i for i, c in enumerate(cells.CLASSES) if c not in NON_RED]
        frac = np.array([inf["nucleus_fraction"] for inf in infos])
        nrbc = pred == cells.CLASSES.index("nucleated_rbc")
        fix = np.isin(pred, [cells.CLASSES.index(c) for c in NON_RED]) & (
            (frac < cells.NUCLEUS_MIN_FRACTION) | (nrbc & (frac < cells.NRBC_MIN_FRACTION)))
        pred[fix] = np.array(red)[probs[fix][:, red].argmax(1)]
    # Head is global-average-pool + linear, so Grad-CAM for class c is exactly sum_k W[c,k] * A_k.
    cam = np.maximum(np.einsum("nk,nkhw->nhw", W[pred], feats), 0)
    cam /= cam.reshape(len(cam), -1).max(1)[:, None, None] + 1e-8
    return probs, pred, cam


def _heat(v):
    v = np.clip(v, 0, 1)
    r = np.clip(3 * v, 0, 1); g = np.clip(3 * v - 1, 0, 1); b = np.clip(3 * v - 2, 0, 1)
    return (np.stack([r, g, b], -1) * 255).astype(np.uint8)


def _png_b64(img, fmt="PNG"):
    buf = io.BytesIO(); img.save(buf, fmt, quality=85); return base64.b64encode(buf.getvalue()).decode()


def _cam_in_box(cam, w, h):
    s = max(w, h)
    big = np.asarray(Image.fromarray((cam * 255).astype(np.uint8)).resize((s, s), Image.BILINEAR)) / 255.0
    return big[(s - h) // 2:(s - h) // 2 + h, (s - w) // 2:(s - w) // 2 + w]


def _thumb(crop, cam):
    g = np.repeat(crop[..., None], 3, -1).astype(np.float32)
    heat = _heat(np.asarray(Image.fromarray((cam * 255).astype(np.uint8)).resize(crop.shape[::-1], Image.BILINEAR)) / 255.0)
    a = 0.45 * (crop > 0)[..., None]
    return Image.fromarray((g * (1 - a) + heat * a).astype(np.uint8)).resize((96, 96), Image.NEAREST)


def _single_cell(rgb):
    g = cells.gray(rgb)
    border = np.concatenate([g[0], g[-1], g[:, 0], g[:, -1]])
    if np.median(border) < 10:  # already a masked single-cell crop with black background
        mask = ndi.binary_fill_holes(g > 5)
    else:
        lab, n = ndi.label(cells.foreground_mask(rgb))
        if n == 0:
            return None
        mask = lab == (np.bincount(lab.ravel())[1:].argmax() + 1)
    crop = cells.normalise_cell(g, mask)
    if crop is None:
        return None
    ys, xs = np.nonzero(mask)
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1), crop, {"large": False, "nucleus_fraction": 0.0}


def analyze(data: bytes):
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("Image is larger than 15 MB.")
    try:
        rgb = cells.load_rgb(io.BytesIO(data))
    except (UnidentifiedImageError, OSError):
        raise ValueError("File is not a readable image (use JPG or PNG).")
    found, _ = cells.segment_smear(rgb)
    mode = "smear"
    if len(found) < 3:
        one = _single_cell(rgb)
        if one is None:
            raise ValueError("No red cells could be detected in this image.")
        found, mode = [one], "single_cell"

    classes = cells.CLASSES
    probs, pred, cam = _classify([c for _, c, _ in found], [info for _, _, info in found])
    white = classes.index("white_cell")
    # Oversized components are kept only as (stain-confirmed) white cells; otherwise they are clumps of red cells.
    keep = [i for i, (_, _, info) in enumerate(found) if pred[i] == white or not info["large"]]
    if not keep:
        raise ValueError("No red cells could be detected in this image.")
    found = [found[i] for i in keep]; probs, pred, cam = probs[keep], pred[keep], cam[keep]
    boxes = [b for b, _, _ in found]; crops = [c for _, c, _ in found]
    _, _, metrics = load_model()
    counts = {c: int((pred == i).sum()) for i, c in enumerate(classes)}
    red = [i for i, c in enumerate(classes) if c not in NON_RED]
    n_red = int(np.isin(pred, red).sum())
    if n_red == 0:
        raise ValueError("No red cells could be detected in this image.")
    n = len(pred)
    # Red-cell shape percentages are out of red cells only (white cells / NRBCs are reported separately).
    pcts = {c: round(100 * counts[c] / n_red, 1) for c in classes if c not in NON_RED}
    abnormal = [i for i in range(n) if classes[pred[i]] != "normal"]

    view = Image.fromarray(rgb.astype(np.uint8)); scale = 1.0
    if max(view.size) > 900:
        scale = 900 / max(view.size); view = view.resize((round(view.width * scale), round(view.height * scale)))
    base = np.asarray(view).astype(np.float32)
    for i in abnormal:
        x0, y0, x1, y1 = [round(v * scale) for v in boxes[i]]
        w, h = x1 - x0, y1 - y0
        if w < 2 or h < 2:
            continue
        c = _cam_in_box(cam[i], w, h)[..., None]
        base[y0:y1, x0:x1] = base[y0:y1, x0:x1] * (1 - 0.5 * c) + _heat(c[..., 0]) * 0.5 * c
    overlay = Image.fromarray(base.astype(np.uint8)); draw = ImageDraw.Draw(overlay)
    for i, (x0, y0, x1, y1) in enumerate(boxes):
        col = COLOURS.get(classes[pred[i]], ABNORMAL_COLOUR)
        draw.rectangle([round(x0 * scale), round(y0 * scale), round(x1 * scale), round(y1 * scale)], outline=col, width=1 if classes[pred[i]] == "normal" else 2)

    order = sorted(abnormal, key=lambda i: -probs[i, pred[i]])[:GALLERY_SIZE]
    gallery = [{"cell_type": classes[pred[i]], "label": cells.LABELS[classes[pred[i]]], "score": round(float(probs[i, pred[i]]), 3),
                "image_png": _png_b64(_thumb(crops[i], cam[i]))} for i in order]
    thal_pct = round(sum(pcts[c] for c in THAL_ASSOCIATED), 1)
    combined = metrics.get("test", {}).get("combined", {})
    return {
        "mode": mode,
        "cells_analysed": n_red,
        "counts": counts,
        "white_cells": counts["white_cell"],
        "nucleated_rbc": counts["nucleated_rbc"],
        "nrbc_per_100_rbc": round(100 * counts["nucleated_rbc"] / n_red, 1),
        "percentages": pcts,
        "labels": cells.LABELS,
        "abnormal_pct": round(100 * sum(counts[c] for c in pcts if c != "normal") / n_red, 1),
        "thalassemia_associated_pct": thal_pct,
        "low_confidence_cells": int((probs.max(1) < 0.5).sum()),
        "red_cells_called_white_or_nucleated_pct": metrics.get("red_cells_called_white_or_nucleated_pct"),
        "overlay_jpeg": _png_b64(overlay, "JPEG"),
        "gallery": gallery,
        "model": {"name": "RBC morphology CNN", "test_accuracy_pct": combined.get("accuracy_pct"),
                  "test_balanced_accuracy_pct": combined.get("balanced_accuracy_pct"),
                  "cross_dataset_accuracy_pct": {k: v["accuracy_pct"] for k, v in metrics.get("cross_dataset", {}).items()}},
        "explanation": "Heatmaps are class-activation maps (Grad-CAM; exact for this global-average-pool network) showing the parts of each cell that drove its predicted shape class.",
        "warning": WARNING,
        "clinical_use_allowed": False,
    }
