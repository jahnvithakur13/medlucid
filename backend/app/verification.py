"""Manual doctor verification (DOCTOR_VERIFICATION=manual): document storage and an advisory OCR check.

India has no public API for the NMC register, so in real mode the doctor uploads a registration certificate and a photo
ID, and an admin looks the number up on the NMC / State Medical Council register before approving. OCR only helps the
admin: it reports whether the registration number and the doctor's name are readable on the certificate. It never
approves anyone. The ID image is deleted as soon as the admin decides."""
import re
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile
from fastapi.responses import FileResponse

DOC_DIR = Path(__file__).resolve().parents[1] / "uploads" / "doctor_docs"
MAX_BYTES = 5 * 1024 * 1024
KINDS = ("certificate", "id")
MEDIA = {".png": "image/png", ".jpg": "image/jpeg", ".pdf": "application/pdf"}


def _sniff(data: bytes):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:5] == b"%PDF-":
        return ".pdf"
    return None


def save(file: UploadFile, previous: str | None):
    """-> (stored name, extension, raw bytes). Trusts the file's bytes, not its name or declared type."""
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="File is too large (max 5 MB).")
    ext = _sniff(data)
    if not ext:
        raise HTTPException(status_code=415, detail="Only PNG, JPEG or PDF files are accepted.")
    DOC_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}{ext}"
    (DOC_DIR / name).write_bytes(data)
    delete(previous)
    return name, ext, data


def delete(name: str | None):
    if name:
        (DOC_DIR / Path(name).name).unlink(missing_ok=True)


def response(name: str | None) -> FileResponse:
    f = DOC_DIR / Path(name or "").name
    if not name or not f.is_file():
        raise HTTPException(status_code=404, detail="Document not found")
    return FileResponse(f, media_type=MEDIA.get(f.suffix, "application/octet-stream"),
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


def _compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def check_certificate(data: bytes, ext: str, number: str, name: str):
    """-> (number_found, name_found); (None, None) when it can't be checked (PDF, unreadable, OCR missing)."""
    if ext == ".pdf":
        return None, None
    try:
        from app import report_reader
        text = report_reader.read_text(data)
    except Exception:
        return None, None
    if not text.strip():
        return None, None
    compact = _compact(text)
    number_found = bool(_compact(number)) and _compact(number) in compact
    tokens = [t for t in re.findall(r"[a-z]+", re.sub(r"\b(dr|prof|mr|mrs|ms)\b\.?", " ", (name or "").lower())) if len(t) >= 3]
    name_found = bool(tokens) and all(t in compact for t in tokens)
    return number_found, name_found
