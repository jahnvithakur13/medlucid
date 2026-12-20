"""Cell segmentation + preprocessing shared by training and the API (numpy/scipy/Pillow only)."""
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

SIZE = 64
CLASSES = ["normal", "target_cell", "teardrop", "elliptocyte", "stomatocyte",
           "spherocyte", "hypochromic", "schistocyte", "spiculated", "white_cell", "nucleated_rbc"]
RED_CELL_CLASSES = CLASSES[:9]
LABELS = {"normal": "Normal", "target_cell": "Target cell", "teardrop": "Teardrop (dacrocyte)",
          "elliptocyte": "Elliptocyte / ovalocyte / pencil", "stomatocyte": "Stomatocyte",
          "spherocyte": "Spherocyte", "hypochromic": "Hypochromic", "schistocyte": "Schistocyte",
          "spiculated": "Spiculated (burr / acanthocyte)",
          "white_cell": "White blood cell", "nucleated_rbc": "Nucleated red cell (normoblast)"}
LARGE_FACTOR = 4.0  # components 1.8-4x the median area may be white cells; kept only if CNN + stain check agree
NUCLEUS_MIN_FRACTION = 0.02
# NRBC calls need a clearly visible nucleus. On ThalassemiaPBS, 0.02 let dense red cells through; at 0.25,
# MLL23 normoblast recall drops only from 62% to 52%.
NRBC_MIN_FRACTION = 0.25


def otsu(values):
    hist, edges = np.histogram(values, bins=256)
    p = hist.astype(float) / hist.sum()
    w = np.cumsum(p); mu = np.cumsum(p * edges[:-1]); mt = mu[-1]
    between = (mt * w - mu) ** 2 / np.maximum(w * (1 - w), 1e-12)
    return edges[int(np.argmax(between))]


def foreground_mask(rgb):
    """Cells are darker than the smear background in the green channel."""
    g = ndi.gaussian_filter(rgb[..., 1].astype(np.float32), 1.0)
    mask = g < otsu(g)
    mask = ndi.binary_opening(mask, iterations=1)
    return ndi.binary_fill_holes(mask)


def gray(rgb):
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def nucleus_fraction(rgb, mask, ref):
    """Share of the component stained like a nucleus (dark purple: much darker than typical cells in green, blue > green).
    ref = median green of all foreground pixels in the smear."""
    G, B = rgb[..., 1], rgb[..., 2]
    m = mask & (G < 0.7 * ref) & (B > G)
    return float(m.sum()) / max(int(mask.sum()), 1)


def normalise_cell(g, mask):
    """Tight crop, standardise intensity inside the cell, black background, pad to square, resize."""
    ys, xs = np.nonzero(mask)
    if len(ys) < 20:
        return None
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    g, mask = g[y0:y1, x0:x1].astype(np.float32), mask[y0:y1, x0:x1]
    vals = g[mask]
    out = np.clip((g - vals.mean()) / (vals.std() + 1e-6) * 40 + 128, 1, 255)
    out[~mask] = 0
    h, w = out.shape; s = max(h, w)
    sq = np.zeros((s, s), np.float32)
    sq[(s - h) // 2:(s - h) // 2 + h, (s - w) // 2:(s - w) // 2 + w] = out
    return np.asarray(Image.fromarray(sq.astype(np.uint8)).resize((SIZE, SIZE), Image.BILINEAR))


def cell_at(rgb, mask_lab, x, y, window=40):
    """Return the normalised crop of the labelled component under (x, y), limited to a window."""
    H, W = mask_lab.shape
    y0, y1, x0, x1 = max(0, y - window), min(H, y + window), max(0, x - window), min(W, x + window)
    lab = mask_lab[y0:y1, x0:x1]
    cy, cx = y - y0, x - x0
    k = lab[min(cy, lab.shape[0] - 1), min(cx, lab.shape[1] - 1)]
    if k == 0:
        r = lab[max(0, cy - 6):cy + 7, max(0, cx - 6):cx + 7]
        nz = r[r > 0]
        if nz.size == 0:
            return None
        k = np.bincount(nz).argmax()
    return normalise_cell(gray(rgb[y0:y1, x0:x1]), lab == k)


def segment_smear(rgb, max_cells=400):
    """Detect single cells in a smear photo. Returns list of (bbox, crop, info). Fragments and border cells are skipped.
    info["large"] marks components 1.8-4x the median area (white-cell candidates or clumps); info["nucleus_fraction"]
    is the share of nucleus-stained pixels."""
    mask = foreground_mask(rgb)
    lab, n = ndi.label(mask)
    if n == 0:
        return [], mask
    areas = ndi.sum(mask, lab, index=np.arange(1, n + 1))
    H, W = mask.shape
    objs = ndi.find_objects(lab)
    keep = [i for i in range(n) if areas[i] >= 30]
    if not keep:
        return [], mask
    med = np.median([areas[i] for i in keep])
    cells = []
    g = gray(rgb)
    ref = float(np.median(rgb[..., 1][mask]))
    for i in keep:
        sl = objs[i]
        y0, y1, x0, x1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        if areas[i] < 0.25 * med or areas[i] > LARGE_FACTOR * med:
            continue
        if y0 == 0 or x0 == 0 or y1 == H or x1 == W:
            continue
        comp = lab[sl] == i + 1
        crop = normalise_cell(g[sl], comp)
        if crop is not None:
            info = {"large": bool(areas[i] > 1.8 * med), "nucleus_fraction": nucleus_fraction(rgb[sl], comp, ref)}
            cells.append(((int(x0), int(y0), int(x1), int(y1)), crop, info))
        if len(cells) >= max_cells:
            break
    return cells, mask


def load_rgb(fp, max_side=1600):
    im = Image.open(fp).convert("RGB")
    if max(im.size) > max_side:
        im.thumbnail((max_side, max_side))
    return np.asarray(im).astype(np.float32)
