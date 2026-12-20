"""Persisting and reading smear analyses for a case. Analyses are shown to doctors only."""

import base64
import json

from fastapi import HTTPException, UploadFile

from app import smear_service
from app.models import SmearAnalysis


def run_bytes(data: bytes):
    """Analyse image bytes; ValueError (unreadable image, no cells) becomes HTTP 422."""
    try:
        return smear_service.analyze(data)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


def run(upload: UploadFile):
    return run_bytes(upload.file.read(smear_service.MAX_UPLOAD_BYTES + 1))


def save(db, case_id: int, result: dict):
    summary = {k: v for k, v in result.items() if k != "overlay_jpeg"}
    row = SmearAnalysis(case_id=case_id, summary=json.dumps(summary), overlay_jpeg=base64.b64decode(result["overlay_jpeg"]))
    db.add(row); db.commit(); db.refresh(row)
    return to_dict(row)


def latest(db, case_id: int):
    row = db.query(SmearAnalysis).filter(SmearAnalysis.case_id == case_id).order_by(SmearAnalysis.id.desc()).first()
    if not row:
        raise HTTPException(status_code=404, detail="No smear analysis for this case")
    return to_dict(row)


def to_dict(row):
    out = json.loads(row.summary)
    out.update(id=row.id, case_id=row.case_id, created_at=row.created_at.isoformat() + "Z",
               overlay_jpeg=base64.b64encode(row.overlay_jpeg).decode())
    return out
