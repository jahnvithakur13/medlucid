"""Builds the unified cell-crop dataset from Chula RBC-12, RBCdataset (Tyas et al. 2022) and MLL23 (Nature Sci Data 2025).
Usage: python build_dataset.py <rbc_data_dir> <out.npz> [<mll23_dir>]"""
import glob, os, re, sys
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
sys.path.insert(0, os.path.dirname(__file__))
from cells import CLASSES, cell_at, foreground_mask, normalise_cell

DATA = sys.argv[1] if len(sys.argv) > 1 else r"C:\project\rbc_data"
OUT = sys.argv[2] if len(sys.argv) > 2 else r"C:\project\rbc_work\cells.npz"
MLL = sys.argv[3] if len(sys.argv) > 3 else r"C:\project\extra_data\mll23"
# MLL23 single-cell images (centre cell). Only the white-cell and normoblast classes are used: they give the CNN
# examples of non-red / nucleated cells so they are not mis-counted as abnormal red-cell shapes.
MLL_CLASSES = {"normoblast": "nucleated_rbc", "basophil": "white_cell", "lymphocyte_neoplastic": "white_cell",
               "lymphocyte_reactive": "white_cell", "metamyelocyte": "white_cell", "myelocyte": "white_cell",
               "neutrophil_band": "white_cell", "smudge_cell": "white_cell"}

CHULA = {0: "normal", 3: "spherocyte", 4: "target_cell", 5: "stomatocyte", 6: "elliptocyte", 7: "teardrop",
         8: "spiculated", 9: "schistocyte", 11: "hypochromic", 12: "elliptocyte"}  # 1 macro, 2 micro, 10 uncategorised dropped
RBC = {"Elliptocyte": "elliptocyte", "pencil": "elliptocyte", "teardrop": "teardrop", "normal": "normal",
       "stomatocyte": "stomatocyte", "TARGETSEL": "target_cell", "hypochromic": "hypochromic",
       "SPERO": "spherocyte", "acantocyte": "spiculated"}

X, y, group, source = [], [], [], []
for t in sorted(glob.glob(os.path.join(DATA, "chula", "Label", "*.txt"))):
    stem = os.path.basename(t)[:-4]
    rows = [l.split() for l in open(t) if len(l.split()) >= 3]
    rows = [(int(a), int(b), int(c)) for a, b, c in rows if int(c) in CHULA]
    if not rows:
        continue
    rgb = np.asarray(Image.open(os.path.join(DATA, "chula", "Dataset", stem + ".jpg")).convert("RGB")).astype(np.float32)
    lab, _ = ndi.label(foreground_mask(rgb))
    for x, yy, c in rows:
        crop = cell_at(rgb, lab, x, yy)
        if crop is not None:
            X.append(crop); y.append(CLASSES.index(CHULA[c])); group.append("chula:" + stem); source.append(0)
n_chula = len(X)
for d in sorted(glob.glob(os.path.join(DATA, "rbcdataset", "*", "*"))):
    if not os.path.isdir(d):
        continue
    key = next(k for k in RBC if k in os.path.basename(d))
    for f in sorted(glob.glob(os.path.join(d, "*.png"))):
        g = np.asarray(Image.open(f).convert("L")).astype(np.float32)
        mask = ndi.binary_fill_holes(g > 0)
        crop = normalise_cell(g, mask)
        if crop is not None:
            smear = re.split(r"\s+objek", os.path.basename(f))[0]
            X.append(crop); y.append(CLASSES.index(RBC[key])); group.append("rbc:" + smear); source.append(1)
n_rbc = len(X) - n_chula
for name, cls in MLL_CLASSES.items():
    for f in sorted(glob.glob(os.path.join(MLL, name, "**", "*.TIF"), recursive=True)):
        rgb = np.asarray(Image.open(f).convert("RGB")).astype(np.float32)
        H, W = rgb.shape[:2]
        lab, _ = ndi.label(foreground_mask(rgb))
        crop = cell_at(rgb, lab, W // 2, H // 2, window=max(H, W) // 2)
        if crop is not None:
            X.append(crop); y.append(CLASSES.index(cls)); group.append("mll:" + os.path.basename(f)); source.append(2)
X, y, source = np.stack(X), np.array(y), np.array(source)
np.savez_compressed(OUT, X=X, y=y, group=np.array(group), source=source)
print(f"chula {n_chula}, rbcdataset {n_rbc}, mll23 {len(X) - n_chula - n_rbc}, groups {len(set(group))}")
for i, c in enumerate(CLASSES):
    print(f"  {c:12s} chula={int(((y == i) & (source == 0)).sum()):5d} rbc={int(((y == i) & (source == 1)).sum()):5d} mll={int(((y == i) & (source == 2)).sum()):5d}")
