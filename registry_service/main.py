"""MedLucid Doctor Registry Service.

Our own verification service (stand-in for a real NMC/ABDM API, which does not exist publicly).
Entries are added by an admin AFTER checking the doctor on the official NMC register.

  GET    /verify?number=NMC-1234     (X-API-Key)    -> {"found", "name", "active", "specialty", "council"}
  GET    /doctors                    (X-Admin-Key)  -> all entries
  PUT    /doctors/{number}           (X-Admin-Key)  -> add/update an entry
  DELETE /doctors/{number}           (X-Admin-Key)
Run from the project root:  backend/venv/bin/python -m uvicorn registry_service.main:app --port 8001
"""
import hmac
import os
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field

from registry_service import store


def _load_env():
    f = Path(__file__).resolve().parent / ".env"
    if f.is_file():
        for line in f.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_env()
API_KEY = os.environ.get("REGISTRY_API_KEY", "")
ADMIN_KEY = os.environ.get("REGISTRY_ADMIN_KEY", "")
if not API_KEY or not ADMIN_KEY:
    raise RuntimeError("Set REGISTRY_API_KEY and REGISTRY_ADMIN_KEY (registry_service/.env)")

app = FastAPI(title="MedLucid Doctor Registry", version="1.0")


def _check(provided: Optional[str], expected: str):
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


class DoctorIn(BaseModel):
    full_name: str = Field(min_length=2)
    council: Optional[str] = None
    specialty: Optional[str] = "Hematology"
    status: Literal["active", "inactive"] = "active"
    note: Optional[str] = None


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/verify")
def verify(number: str = Query(min_length=3, max_length=40), x_api_key: Optional[str] = Header(default=None)):
    _check(x_api_key, API_KEY)
    row = store.get(number)
    if not row:
        return {"found": False}
    return {"found": True, "name": row["full_name"], "active": row["status"] == "active",
            "specialty": row["specialty"], "council": row["council"]}


@app.get("/doctors")
def list_doctors(x_admin_key: Optional[str] = Header(default=None)):
    _check(x_admin_key, ADMIN_KEY)
    return store.all_doctors()


@app.put("/doctors/{number}")
def put_doctor(number: str, body: DoctorIn, x_admin_key: Optional[str] = Header(default=None)):
    _check(x_admin_key, ADMIN_KEY)
    store.upsert(number, body.full_name, body.council, body.specialty, body.status, body.note)
    return {"saved": store.normalize(number)}


@app.delete("/doctors/{number}")
def delete_doctor(number: str, x_admin_key: Optional[str] = Header(default=None)):
    _check(x_admin_key, ADMIN_KEY)
    if not store.delete(number):
        raise HTTPException(status_code=404, detail="Not found")
    return {"deleted": store.normalize(number)}
