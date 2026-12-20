"""Reads lab values from a photo/scan of a report, entirely on this server (local OCR, nothing is sent to any
outside service). The result only PRE-FILLS the form; the patient reviews it before submitting.

OCR can misread, so every value is range-checked against the same bounds the form uses, and anything unclear is
left blank rather than guessed."""
import io
import logging
import re
import threading

log = logging.getLogger("medlucid.report_reader")
_engine = None
_lock = threading.Lock()

# (min, max) — same gross-error bounds as schemas.LabValues
BOUNDS = {
    "cbc_hb": (0.1, 25), "cbc_mcv": (30, 200), "cbc_mch": (5, 70), "age": (0, 120),
    "cbc_hba2": (0, 100), "cbc_hbf": (0, 100), "weight_kg": (1, 400),
}
NUM = re.compile(r"[<>]?\s*(\d+(?:[.,]\d+)?)")
BLOOD = re.compile(r"\b(AB|A|B|O)\s*(\+|-|–|positive|negative|pos|neg)(?![a-z])", re.I)

# label regexes are matched against the row's first cell, lower-cased with all spaces removed
LABELS = [
    ("cbc_hba2", re.compile(r"^(hb|hemoglobin|haemoglobin)?a2|^hba2")),
    ("cbc_hbf", re.compile(r"^hbf|^fetalh")),
    ("cbc_rdw", re.compile(r"^rdw(-?cv)?(\(.*\))?[:.]?$|^redcelldistributionwidth(-?cv)?(\(.*\))?[:.]?$|^rdwcv")),
    ("cbc_mch", re.compile(r"^mch(\(.*\))?[:.]?$|\(mch\)|^meancorpuscularhemoglobin(?!conc)")),
    ("cbc_mcv", re.compile(r"^mcv|\(mcv\)|^meancorpuscularvolume")),
    ("cbc_hb", re.compile(r"^(hemoglobin|haemoglobin|hgb|hb)(\(.*\))?[:.]?$")),
    ("weight_kg", re.compile(r"^(body)?weight")),
]


def _ocr():
    global _engine
    with _lock:
        if _engine is None:
            from rapidocr_onnxruntime import RapidOCR  # imported lazily: it is large and only needed here
            _engine = RapidOCR()
        return _engine


def _rows(items):
    """Group OCR boxes into visual rows (by vertical centre), each row sorted left→right."""
    boxes = []
    for box, text, _conf in items:
        ys = [p[1] for p in box]; xs = [p[0] for p in box]
        boxes.append({"x": min(xs), "yc": (min(ys) + max(ys)) / 2, "h": max(ys) - min(ys), "t": text.strip()})
    boxes.sort(key=lambda b: b["yc"])
    rows = []
    for b in boxes:
        if rows and abs(rows[-1][0]["yc"] - b["yc"]) <= max(5, 0.5 * b["h"]):
            rows[-1].append(b)
        else:
            rows.append([b])
    return [sorted(r, key=lambda b: b["x"]) for r in rows]


def _number(cells):
    for cell in cells:
        m = NUM.fullmatch(cell.strip().rstrip("%").strip()) or NUM.match(cell.strip())
        if m:
            try:
                return float(m.group(1).replace(",", "."))
            except ValueError:
                pass
    return None


def parse(items):
    """items: RapidOCR output [(box, text, confidence), ...] -> dict of recognised values."""
    found = {}
    for row in _rows(items):
        cells = [b["t"] for b in row]
        label = re.sub(r"\s+", "", cells[0].lower())
        rest = cells[1:]
        full = " ".join(cells)
        if re.match(r"^age", label):
            m = re.search(r"(\d{1,3})", cells[0][3:]) or (re.search(r"(\d{1,3})", cells[1]) if rest else None)
            if m and "age" not in found:
                found["age"] = float(m.group(1))
            continue
        if re.match(r"^(blood(group|type)|abo)", label) and "blood_type" not in found:
            m = BLOOD.search(full)
            if m:
                sign = "+" if m.group(2).lower() in ("+", "positive", "pos") else "-"
                found["blood_type"] = m.group(1).upper() + sign
            continue
        if re.match(r"^(bp|bloodpressure)", label) and "bp_systolic" not in found:
            m = re.search(r"(\d{2,3})\s*/\s*(\d{2,3})", full)
            if m:
                found["bp_systolic"], found["bp_diastolic"] = int(m.group(1)), int(m.group(2))
            continue
        for key, rx in LABELS:
            if rx.search(label) and key not in found:
                # the first number after the label cell is the result; later numbers are reference ranges
                value = _number(rest) if rest else _number([re.sub(r"^[^\d<>]*", "", cells[0])])
                if value is not None:
                    found[key] = value
                break
    clean = {}
    for key, value in found.items():
        lo_hi = BOUNDS.get(key)
        if lo_hi and not (lo_hi[0] <= value <= lo_hi[1]):
            continue  # implausible => probably a misread; leave blank
        if key in ("bp_systolic", "bp_diastolic"):
            if not (50 <= value <= 300 if key == "bp_systolic" else 30 <= value <= 200):
                continue
        clean[key] = value
    return clean


def extract(image_bytes: bytes) -> dict:
    """Run OCR on PNG/JPEG bytes and return the recognised fields (possibly empty)."""
    import numpy as np
    from PIL import Image
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    items, _ = _ocr()(np.array(img))
    return parse(items or [])


def read_text(image_bytes: bytes) -> str:
    """All text OCR finds on an image, joined by spaces (used to sanity-check a registration certificate)."""
    import numpy as np
    from PIL import Image
    items, _ = _ocr()(np.array(Image.open(io.BytesIO(image_bytes)).convert("RGB")))
    return " ".join(t for _b, t, _c in (items or []))


def warm_up():
    """Load the OCR engine in the background at startup so the first patient upload isn't slow."""
    def _go():
        try:
            _ocr()
        except Exception:
            log.warning("OCR engine not available; report auto-fill is disabled", exc_info=True)
    threading.Thread(target=_go, daemon=True).start()
