"""Trains the RBC morphology CNN. Usage: python train_cnn.py <cells.npz> <out_dir>

Environment options (defaults reproduce the shipped model):
  MODE=all|cross|combined   cross = cross-dataset experiments only, no export
  NORM=none|fg              fg = standardise each cell's foreground intensity inside the network (removes stain / exposure differences)
  AUG=basic|strong          strong = wider contrast / gamma / blur / scale augmentation
  EPOCHS, CROSS_EPOCHS, THREADS, SEED
  DEVICE=cpu|mps|cuda       training device (the exported ONNX model is device-independent)
"""
import json, os, sys, time
import numpy as np, torch, torch.nn as nn, torch.nn.functional as F
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, f1_score
sys.path.insert(0, os.path.dirname(__file__))
from cells import CLASSES, LABELS, SIZE

SEED = int(os.environ.get("SEED", 42)); NORM = os.environ.get("NORM", "none"); AUG = os.environ.get("AUG", "basic")
DEV = torch.device(os.environ.get("DEVICE", "cpu"))
torch.manual_seed(SEED); np.random.seed(SEED); torch.set_num_threads(int(os.environ.get("THREADS", 8)))
NPZ, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
d = np.load(NPZ); X, y, groups, source = d["X"], d["y"], d["group"], d["source"]


class Net(nn.Module):
    def __init__(self, n=len(CLASSES)):
        super().__init__()
        def blk(i, o): return nn.Sequential(nn.Conv2d(i, o, 3, padding=1, bias=False), nn.BatchNorm2d(o), nn.ReLU(inplace=True))
        self.features = nn.Sequential(blk(1, 32), blk(32, 32), nn.MaxPool2d(2), blk(32, 64), blk(64, 64), nn.MaxPool2d(2),
                                      blk(64, 128), blk(128, 128), nn.MaxPool2d(2), blk(128, 192))
        self.drop = nn.Dropout(0.3)
        self.fc = nn.Linear(192, n)

    def forward(self, x):
        f = self.features(x)
        return self.fc(self.drop(f.mean((2, 3)))), f


def split_groups(mask, seed=0):
    g = np.unique(groups[mask]); rng = np.random.default_rng(seed); rng.shuffle(g)
    n = len(g); return set(g[:int(.7 * n)]), set(g[int(.7 * n):int(.85 * n)]), set(g[int(.85 * n):])


def prep(xb):
    """Optional per-cell foreground standardisation (part of the exported network, so serving needs no change)."""
    if NORM != "fg":
        return xb
    fg = (xb > 0.02).float()
    n = fg.sum((1, 2, 3), keepdim=True).clamp(min=1)
    mean = (xb * fg).sum((1, 2, 3), keepdim=True) / n
    std = (((xb - mean) ** 2) * fg).sum((1, 2, 3), keepdim=True).div(n).add(1e-4).sqrt()
    return (((xb - mean) / std) * 0.2 + 0.5).clamp(0, 1) * fg


def augment(xb):
    b = xb.shape[0]; dev = xb.device
    ang = torch.rand(b, device=dev) * 2 * np.pi; sc = (0.8 + 0.4 * torch.rand(b, device=dev)) if AUG == "strong" else (0.9 + 0.2 * torch.rand(b, device=dev))
    cos, sin = torch.cos(ang) / sc, torch.sin(ang) / sc
    theta = torch.stack([torch.stack([cos, -sin, torch.zeros(b, device=dev)], 1), torch.stack([sin, cos, torch.zeros(b, device=dev)], 1)], 1)
    xb = F.grid_sample(xb, F.affine_grid(theta, xb.shape, align_corners=False), align_corners=False)
    xb = torch.where(torch.rand(b, 1, 1, 1, device=dev) < .5, xb.flip(3), xb)
    fg = (xb > 0.02).float()
    if AUG == "strong":
        xb = xb.clamp(0, 1) ** (0.6 + 1.0 * torch.rand(b, 1, 1, 1, device=dev))                       # gamma: exposure / stain differences
        xb = (xb + (torch.rand(b, 1, 1, 1, device=dev) - .5) * .35) * (0.6 + 0.8 * torch.rand(b, 1, 1, 1, device=dev))
    else:
        xb = (xb + (torch.rand(b, 1, 1, 1, device=dev) - .5) * .15) * (0.8 + 0.4 * torch.rand(b, 1, 1, 1, device=dev))
    blur = torch.rand(b, device=dev) < (.5 if AUG == "strong" else .3)
    if blur.any():
        k = torch.tensor([[1., 2, 1], [2, 4, 2], [1, 2, 1]], device=dev).view(1, 1, 3, 3) / 16
        xb[blur] = F.conv2d(xb[blur], k, padding=1)
    xb = xb + torch.randn_like(xb) * 0.03 * (torch.rand(b, 1, 1, 1, device=dev) < .5)
    return xb * fg


def to_t(idx): return (torch.from_numpy(X[idx]).float().unsqueeze(1) / 255.).to(DEV)


def predict(model, idx, bs=512):
    model.eval(); out = []
    with torch.no_grad():
        for i in range(0, len(idx), bs):
            out.append(F.softmax(model(prep(to_t(idx[i:i + bs])))[0], 1).cpu().numpy())
    return np.concatenate(out) if out else np.zeros((0, len(CLASSES)))


def metrics(idx, p):
    yt, yp = y[idx], p.argmax(1)
    present = sorted(set(yt))
    rng = np.random.default_rng(0); g = groups[idx]; ug = np.unique(g); boot = []
    gi = {k: np.nonzero(g == k)[0] for k in ug}
    for _ in range(300):
        s = np.concatenate([gi[k] for k in rng.choice(ug, len(ug))]); boot.append((yt[s] == yp[s]).mean())
    return {"n_cells": int(len(idx)), "n_smears": int(len(ug)), "accuracy_pct": round(100 * float((yt == yp).mean()), 1),
            "accuracy_95ci_pct": [round(100 * float(np.percentile(boot, q)), 1) for q in (2.5, 97.5)],
            "balanced_accuracy_pct": round(100 * balanced_accuracy_score(yt, yp), 1),
            "macro_f1_pct": round(100 * f1_score(yt, yp, labels=present, average="macro"), 1),
            "per_class_recall_pct": {CLASSES[k]: round(100 * float((yp[yt == k] == k).mean()), 1) for k in present},
            "confusion_matrix": {"labels": [CLASSES[k] for k in present], "matrix": confusion_matrix(yt, yp, labels=present).tolist()}}


def train(tr, va, epochs=25, tag=""):
    model = Net().to(DEV); opt = torch.optim.AdamW(model.parameters(), 2e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, 3e-3, total_steps=epochs * (len(tr) // 128 + 1))
    cnt = np.bincount(y[tr], minlength=len(CLASSES)).astype(float)
    w = torch.tensor(np.where(cnt > 0, (cnt.sum() / np.maximum(cnt, 1)) ** .5, 0), dtype=torch.float32); w /= w[w > 0].mean(); w = w.to(DEV)
    best, best_state = -1, None
    for ep in range(epochs):
        model.train(); perm = np.random.permutation(tr); t0 = time.time()
        for i in range(0, len(perm), 128):
            b = perm[i:i + 128]
            logits, _ = model(prep(augment(to_t(b))))
            loss = F.cross_entropy(logits, torch.from_numpy(y[b]).long().to(DEV), weight=w, label_smoothing=.05)
            opt.zero_grad(); loss.backward(); opt.step(); sched.step()
        pv = predict(model, va); f1 = f1_score(y[va], pv.argmax(1), average="macro")
        if f1 > best: best, best_state = f1, {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        print(f"{tag} ep{ep + 1:02d} loss {loss.item():.3f} val macroF1 {100 * f1:.1f} ({time.time() - t0:.0f}s)", flush=True)
    model.load_state_dict(best_state); return model


split = {}
SOURCES = sorted(set(source.tolist()))
for s in SOURCES:
    m = source == s; a, b, c = split_groups(m, seed=s)
    split[s] = [np.nonzero(m & np.isin(groups, list(z)))[0] for z in (a, b, c)]
src = {0: "chula", 1: "rbcdataset", 2: "mll23"}
report = {"normalisation": NORM, "augmentation": AUG, "seed": SEED, "classes": CLASSES, "labels": LABELS, "input_size": SIZE, "split": "70/15/15 by source smear image, per dataset", "datasets": {
    "chula": "Chula RBC-12 (Naruenatthanaset et al. 2021), Chulalongkorn University, Thailand",
    "rbcdataset": "RBCdataset (Tyas et al. 2022, doi:10.17632/rfdz6wfzn4.1), Universitas Gadjah Mada, Indonesia",
    "mll23": "MLL23 (Nature Scientific Data 2025, doi:10.1038/s41597-025-06223-x), Munich Leukemia Laboratory; white-cell and normoblast images only, split by image (no patient IDs)"}}

mode = os.environ.get("MODE", "all")
if mode in ("all", "cross"):
    report["cross_dataset"] = {}
    for a, b in ((0, 1), (1, 0)):
        model = train(split[a][0], split[a][1], epochs=int(os.environ.get("CROSS_EPOCHS", 15)), tag=f"{src[a]}->{src[b]}")
        test = np.concatenate(split[b])
        test = test[np.isin(y[test], np.unique(y[split[a][0]]))]
        report["cross_dataset"][f"train_{src[a]}_test_{src[b]}"] = metrics(test, predict(model, test))
        print(f"cross {src[a]}->{src[b]}:", report["cross_dataset"][f"train_{src[a]}_test_{src[b]}"]["accuracy_pct"], flush=True)

if mode == "cross":
    json.dump(report, open(os.path.join(OUT, f"cross_{NORM}_{AUG}_s{SEED}.json"), "w"), indent=1); sys.exit(0)

tr = np.concatenate([split[s][0] for s in SOURCES]); va = np.concatenate([split[s][1] for s in SOURCES])
model = train(tr, va, epochs=int(os.environ.get("EPOCHS", 30)), tag="combined")
report["train_cells"] = int(len(tr))
report["test"] = {src[s]: metrics(split[s][2], predict(model, split[s][2])) for s in SOURCES}
both = np.concatenate([split[0][2], split[1][2]]); report["test"]["combined"] = metrics(both, predict(model, both))  # red-cell datasets
everything = np.concatenate([split[s][2] for s in SOURCES]); report["test"]["all_sources"] = metrics(everything, predict(model, everything))
pb = predict(model, both).argmax(1); non_red = [CLASSES.index(c) for c in ("white_cell", "nucleated_rbc") if c in CLASSES]
report["red_cells_called_white_or_nucleated_pct"] = round(100 * float(np.isin(pb, non_red).mean()), 2)
pt = predict(model, both); maj = np.bincount(y[tr]).argmax()
report["majority_baseline_accuracy_pct"] = round(100 * float((y[both] == maj).mean()), 1)
for k, v in report["test"].items(): print(k, v["accuracy_pct"], v["accuracy_95ci_pct"], "bal", v["balanced_accuracy_pct"], "F1", v["macro_f1_pct"])

model = model.cpu(); DEV = torch.device("cpu")   # export on CPU
model.eval()
class Export(nn.Module):
    def __init__(s, m): super().__init__(); s.m = m
    def forward(s, x):
        logits, f = s.m(prep(x)); return F.softmax(logits, 1), f
torch.onnx.export(Export(model), torch.zeros(1, 1, SIZE, SIZE), os.path.join(OUT, "rbc_cnn.onnx"), input_names=["image"],
                  output_names=["probs", "features"], dynamic_axes={"image": {0: "n"}, "probs": {0: "n"}, "features": {0: "n"}}, dynamo=False)
np.savez(os.path.join(OUT, "rbc_cam_weights.npz"), W=model.fc.weight.detach().numpy())
torch.save(model.state_dict(), os.path.join(OUT, "rbc_cnn.pt"))
json.dump(report, open(os.path.join(OUT, "rbc_metrics.json"), "w"), indent=1)
print("saved", OUT)
