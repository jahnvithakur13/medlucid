"""Blood-smear image storage. Files live outside the web root and are only served through authorised endpoints."""
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile
from fastapi.responses import FileResponse

UPLOAD_DIR = Path(__file__).resolve().parents[1] / "uploads" / "smears"
MAX_BYTES = 5 * 1024 * 1024


def _sniff(data: bytes):
    """Trust the file's bytes, not its name or declared type. -> (extension, media_type) or None."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png", "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg", "image/jpeg"
    return None


def save_smear(file: UploadFile, previous: str | None) -> str:
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="Image is too large (max 5 MB).")
    kind = _sniff(data)
    if not kind:
        raise HTTPException(status_code=415, detail="Only PNG or JPEG images are accepted.")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}{kind[0]}"
    (UPLOAD_DIR / name).write_bytes(data)
    if previous:
        (UPLOAD_DIR / Path(previous).name).unlink(missing_ok=True)
    return name


def smear_response(path: str | None) -> FileResponse:
    if not path:
        raise HTTPException(status_code=404, detail="No blood-smear image on this case")
    f = UPLOAD_DIR / Path(path).name  # .name blocks any path tricks
    if not f.is_file():
        raise HTTPException(status_code=404, detail="Image file missing")
    media = "image/png" if f.suffix == ".png" else "image/jpeg"
    return FileResponse(f, media_type=media, headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})
